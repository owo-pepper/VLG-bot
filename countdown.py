"""New Year countdown (slash + `!v` prefix)."""
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands

# Midnight on 1 January 2027 in Danish time (UTC+1). Change the offset for another timezone.
NEW_YEAR = datetime(2027, 1, 1, tzinfo=timezone(timedelta(hours=1)))
ARRIVED_MESSAGE = "2027 just arrived, its too early.."


def countdown_text(now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    remaining = NEW_YEAR - now
    if remaining <= timedelta(0):
        return ARRIVED_MESSAGE

    # Round up so it never shows 0 seconds before midnight.
    total = remaining.days * 86400 + remaining.seconds + (1 if remaining.microseconds else 0)
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    return (
        "🎆 **Countdown to 2027**\n"
        f"**{days}**d **{hours}**h **{minutes}**m **{seconds}**s left\n"
        f"Midnight hits <t:{int(NEW_YEAR.timestamp())}:R>"
    )


def setup(bot: discord.Client, tree: app_commands.CommandTree) -> None:
    @tree.command(name="newyear", description="Countdown to the New Year")
    async def newyear_command(interaction: discord.Interaction):
        await interaction.response.send_message(countdown_text())
