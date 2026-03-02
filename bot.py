import re
import uuid
import logging
from datetime import timedelta

import httpx
import discord
from discord import Message, Poll, PollMedia
from discord.ext import commands
from a2a.client import A2AClient
from a2a.types import (
    SendMessageRequest,
    MessageSendParams,
    Message as A2AMessage,
    TextPart,
    Role,
)

MAX_LENGTH = 2000
POLL_PATTERN = re.compile(r'<poll>(.*?)</poll>', re.DOTALL)


class BotAgent:
    """
    A single Discord bot instance connected to one A2A agent endpoint.
    All state (channel_contexts, config) is instance-local so multiple
    BotAgent instances never share session data.
    """

    def __init__(
        self,
        name: str,
        discord_token: str,
        agent_url: str,
        api_key: str | None,
        mention_only: bool,
        channel_only: list[str],
    ):
        self.name = name
        self.discord_token = discord_token
        self.agent_url = agent_url
        self.api_key = api_key
        self.mention_only = mention_only
        self.channel_only = channel_only

        # Per-bot, per-channel session storage: {channel_id: contextId}
        self.channel_contexts: dict[str, str] = {}

        self.logger = logging.getLogger(f"bot.{name}")

        intents = discord.Intents.default()
        intents.message_content = True
        self._bot = commands.Bot(command_prefix="!", intents=intents)

        self._register_handlers()

    def _register_handlers(self):
        @self._bot.event
        async def on_ready():
            self.logger.info(
                f"Bot logged in as {self._bot.user} (ID: {self._bot.user.id})"
            )

        @self._bot.event
        async def on_message(message: Message):
            await self._handle_message(message)

    async def start(self):
        """Start this bot as a coroutine (non-blocking, for asyncio.gather)."""
        self.logger.info(f"Starting bot '{self.name}'...")
        await self._bot.start(self.discord_token)

    async def _handle_message(self, message: Message):
        if message.author.bot:
            return

        content = message.content.strip()
        channel_id = str(message.channel.id)

        if self.mention_only and message.guild and self._bot.user not in message.mentions:
            return

        if self.channel_only and channel_id not in self.channel_only:
            return

        self.logger.info(f"Processing message in channel {channel_id}")

        if content.lower() in ['!reset', '!clear', '!new']:
            if channel_id in self.channel_contexts:
                del self.channel_contexts[channel_id]
                await message.reply("🔄 Session context cleared. Starting fresh conversation.")
                self.logger.info(f"Session reset for channel {channel_id}")
            else:
                await message.reply("ℹ️ No active session to clear.")
            return

        try:
            await message.channel.typing()
            response = await self._invoke_a2a_agent(content, channel_id)

            text_response, polls = self._parse_polls(response)

            if text_response:
                if len(text_response) <= MAX_LENGTH:
                    await message.reply(text_response)
                else:
                    chunks = self._split_by_lines(text_response)
                    await message.reply(chunks[0])
                    for chunk in chunks[1:]:
                        await message.channel.send(chunk)

            for poll_data in polls:
                await self._send_poll(
                    message.channel,
                    poll_data['question'],
                    poll_data['options'],
                )

        except Exception as e:
            self.logger.error(f"Error handling message: {e}")
            await message.reply(f"❌ Error while talking to agent '{self.name}': {e}")

    async def _invoke_a2a_agent(self, input_text: str, channel_id: str) -> str:
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"ApiKey {self.api_key}"

        async with httpx.AsyncClient(timeout=600.0, headers=headers) as httpx_client:
            a2a_client = A2AClient(httpx_client=httpx_client, url=self.agent_url)

            existing_context_id = self.channel_contexts.get(channel_id)
            if existing_context_id:
                self.logger.info(f"Using existing context for channel {channel_id}")

            text_part = TextPart(text=input_text)
            message = A2AMessage(
                messageId=str(uuid.uuid4()),
                role=Role.user,
                parts=[text_part],
                contextId=existing_context_id,
            )

            params = MessageSendParams(message=message)
            request = SendMessageRequest(id=str(uuid.uuid4()), params=params)

            response = await a2a_client.send_message(request)

            self.logger.info(f"Received response from agent for channel {channel_id}")

            if hasattr(response.root, 'error') and response.root.error:
                return f"Agent returned error: {response.root.error.message}"

            if hasattr(response.root, 'result') and response.root.result:
                result = response.root.result

                context_id = getattr(result, 'context_id', None)
                if context_id:
                    self.logger.info(f"Storing context for channel {channel_id}")
                    self.channel_contexts[channel_id] = context_id
                elif hasattr(result, 'id') and result.id:
                    self.logger.info(f"Using task ID as context for channel {channel_id}")
                    self.channel_contexts[channel_id] = result.id
                else:
                    self.logger.warning("No contextId found in result for session continuity")

                if hasattr(result, 'artifacts') and result.artifacts:
                    extracted_texts = []
                    for artifact in result.artifacts:
                        if hasattr(artifact, 'parts') and artifact.parts:
                            for part in artifact.parts:
                                actual_part = part.root
                                if hasattr(actual_part, 'text'):
                                    extracted_texts.append(actual_part.text)
                    return "".join(extracted_texts)

                elif hasattr(result, 'parts') and result.parts:
                    return "".join(
                        part.root.text
                        for part in result.parts
                        if hasattr(part.root, 'text')
                    )

                else:
                    self.logger.warning("Unexpected result format")
                    return str(result)

            self.logger.warning("No result found in response")
            return "No response received from agent"

    @staticmethod
    def _parse_polls(text: str) -> tuple[str, list[dict]]:
        polls = []
        for match in POLL_PATTERN.findall(text):
            parts = [p.strip() for p in match.split('|')]
            if len(parts) >= 3:
                polls.append({'question': parts[0], 'options': parts[1:]})
        remaining_text = POLL_PATTERN.sub('', text).strip()
        return remaining_text, polls

    @staticmethod
    async def _send_poll(channel, question: str, options: list[str], duration_hours: int = 24):
        poll = Poll(
            question=PollMedia(text=question[:300]),
            duration=timedelta(hours=duration_hours),
        )
        for opt in options[:10]:
            poll.add_answer(text=opt[:55])
        await channel.send(poll=poll)

    @staticmethod
    def _split_by_lines(text: str, max_len: int = MAX_LENGTH) -> list[str]:
        lines = text.splitlines(keepends=True)
        chunks = []
        current = ""
        for line in lines:
            if len(current) + len(line) > max_len:
                chunks.append(current)
                current = line
            else:
                current += line
        if current:
            chunks.append(current)
        return chunks
