import asyncio
import json
import logging
import os

from bot import BotAgent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("main")


def load_agents_config(path: str = "agents.json") -> dict:
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"{path} not found. Copy agents.example.json to agents.json and fill in your values."
        )
    with open(path, "r", encoding="utf-8") as f:
        config = json.load(f)
    if "agents" not in config or not config["agents"]:
        raise ValueError("agents.json must contain a non-empty 'agents' list.")
    return config


def resolve_agent_config(agent_data: dict, global_config: dict) -> dict:
    """Merge per-agent config with global defaults. Per-agent wins if not null."""
    if agent_data.get("mention_only") is not None:
        mention_only = bool(agent_data["mention_only"])
    else:
        mention_only = bool(global_config.get("mention_only", False))

    if agent_data.get("channel_only") is not None:
        channel_only = [str(c) for c in agent_data["channel_only"]]
    else:
        channel_only = [str(c) for c in global_config.get("channel_only", [])]

    return {
        "name": agent_data["name"],
        "discord_token": agent_data["discord_token"],
        "agent_url": agent_data["agent_url"],
        "api_key": agent_data.get("api_key"),
        "mention_only": mention_only,
        "channel_only": channel_only,
    }


async def main():
    logger.info("Loading agents.json...")
    config = load_agents_config("agents.json")
    global_config = config.get("global", {})

    agents_raw = config["agents"]
    logger.info(f"Found {len(agents_raw)} agent(s) to start.")

    bot_agents = []
    for agent_data in agents_raw:
        resolved = resolve_agent_config(agent_data, global_config)
        bot_instance = BotAgent(
            name=resolved["name"],
            discord_token=resolved["discord_token"],
            agent_url=resolved["agent_url"],
            api_key=resolved["api_key"],
            mention_only=resolved["mention_only"],
            channel_only=resolved["channel_only"],
        )
        bot_agents.append(bot_instance)
        logger.info(f"Configured agent: '{resolved['name']}' -> {resolved['agent_url']}")

    results = await asyncio.gather(
        *[agent.start() for agent in bot_agents],
        return_exceptions=True,
    )

    for agent, result in zip(bot_agents, results):
        if isinstance(result, Exception):
            logger.error(f"Agent '{agent.name}' failed: {result}")


if __name__ == "__main__":
    asyncio.run(main())
