import os
import random
import sqlite3
import threading
from collections import Counter
from typing import Optional

import discord
from discord import app_commands

# Persist per-guild message totals in the bot's SQLite database.
_DB_PATH = os.environ.get("DB_PATH", "bot.db")
_db = sqlite3.connect(_DB_PATH, check_same_thread=False)
_db.execute(
    """CREATE TABLE IF NOT EXISTS message_counts (
        guild_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        total INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, user_id)
    )"""
)
_db.commit()
XP_COOLDOWN_SECONDS = 60


def _add_xp_columns(db: sqlite3.Connection) -> None:
    """Upgrade older databases. Existing totals become XP, so nobody loses a level."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(message_counts)")}
    if "xp" in columns and "last_xp_at" in columns:
        return
    with db:
        if "xp" not in columns:
            db.execute("ALTER TABLE message_counts ADD COLUMN xp INTEGER NOT NULL DEFAULT 0")
            db.execute("UPDATE message_counts SET xp = total")
        if "last_xp_at" not in columns:
            db.execute("ALTER TABLE message_counts ADD COLUMN last_xp_at REAL NOT NULL DEFAULT 0")


_add_xp_columns(_db)
_db_lock = threading.Lock()
# During a backfill, keep messages sent after its cutoff separate. This lets
# the scan rebuild historical totals without losing or double-counting new chat.
_active_scans = {}

_COMMANDS = {}

PREFIX_HELP = (
    "**🎮 Fun & utility (`!v`)**\n"
    "**Random:** `cat`, `dog`, `meme`, `joke`, `fact`, `ship @a [@b]`, `choose a, b, c`\n"
    "**Info:** `help`, `leaderboard` / `lb` (levels and message totals)"
)


def setup(bot: discord.Client, tree: app_commands.CommandTree):
    def slash(name: str, description: str):
        if name in _COMMANDS:
            raise RuntimeError(f"Duplicate slash command name registered: {name}")

        def deco(fn):
            fn = app_commands.guild_only()(fn)
            cmd = tree.command(name=name, description=description)(fn)
            _COMMANDS[name] = cmd
            return cmd

        return deco

    @slash("cat", "Get a random cat picture")
    async def cat(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://api.thecatapi.com/v1/images/search") as resp:
                    data = await resp.json() if resp.status == 200 else None
        except Exception:
            data = None
        if not data:
            return await interaction.followup.send("😿 The cat service is napping. Try again in a moment.")
        e = discord.Embed(title="🐱 Meow!", color=discord.Color.orange())
        e.set_image(url=data[0]["url"])
        await interaction.followup.send(embed=e)

    @slash("dog", "Get a random dog picture")
    async def dog(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://dog.ceo/api/breeds/image/random") as resp:
                    data = await resp.json() if resp.status == 200 else None
        except Exception:
            data = None
        if not data or "message" not in data:
            return await interaction.followup.send("🐶 The dog service is out for a walk. Try again in a moment.")
        e = discord.Embed(title="🐶 Woof!", color=discord.Color.orange())
        e.set_image(url=data["message"])
        await interaction.followup.send(embed=e)

    @slash("meme", "Get a random meme")
    async def meme(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://meme-api.com/gimme") as resp:
                    data = await resp.json() if resp.status == 200 else None
        except Exception:
            data = None
        if not data or not data.get("url") or data.get("nsfw") or data.get("spoiler"):
            return await interaction.followup.send("😵 Couldn't fetch a meme right now.")
        e = discord.Embed(title=data.get("title", "Meme")[:250], url=data.get("postLink"), color=discord.Color.random())
        e.set_image(url=data["url"])
        e.set_footer(text=f"r/{data.get('subreddit', 'memes')}")
        await interaction.followup.send(embed=e)

    @slash("joke", "Get a random joke")
    async def joke(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://official-joke-api.appspot.com/random_joke") as resp:
                    data = await resp.json() if resp.status == 200 else None
        except Exception:
            data = None
        if not data or "setup" not in data:
            return await interaction.followup.send("🤡 I forgot the joke. Try again in a moment.")
        await interaction.followup.send(f"**{data['setup']}**\n||{data['punchline']}||")

    @slash("fact", "Get a random fact")
    async def fact(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get("https://uselessfacts.jsph.pl/api/v2/facts/random", params={"language": "en"}) as resp:
                    data = await resp.json() if resp.status == 200 else None
        except Exception:
            data = None
        if not data or "text" not in data:
            return await interaction.followup.send("📚 My fact book is closed right now. Try again in a moment.")
        await interaction.followup.send(f"📚 **Did you know?**\n{data['text']}")

    @slash("ship", "Check how compatible two members are")
    @app_commands.describe(first="The first member", second="The second member (leave empty for yourself)")
    async def ship(interaction: discord.Interaction, first: discord.Member, second: Optional[discord.Member] = None):
        other = second or interaction.user
        a, b = sorted((first.id, other.id))
        pct = int(__import__("hashlib").md5(f"{a}-{b}".encode()).hexdigest()[:6], 16) % 101
        verdict = "Better as strangers. 💔"
        if pct < 25:
            verdict = "Better as strangers. 💔"
        elif pct < 50:
            verdict = "Just friends... maybe. 🤝"
        elif pct < 75:
            verdict = "There's a spark! ✨"
        elif pct < 90:
            verdict = "A great match! 💕"
        else:
            verdict = "Soulmates! 💘"
        n1, n2 = first.display_name, other.display_name
        ship_name = n1[:max(1, len(n1) // 2)] + n2[len(n2) // 2:]
        embed = discord.Embed(
            title=f"💞 {n1} x {n2}",
            description=f"**Ship name:** {ship_name}\n`{'█' * int(20 * pct / 100) + '░' * (20 - int(20 * pct / 100))}` **{pct}%**\n{verdict}",
            color=discord.Color.magenta(),
        )
        await interaction.response.send_message(embed=embed)

    @slash("choose", "Let the bot pick between options")
    @app_commands.describe(options="Separate options with commas, e.g. pizza, sushi, tacos")
    async def choose(interaction: discord.Interaction, options: str):
        parts = [p.strip() for p in options.replace(" or ", ",").split(",") if p.strip()]
        if len(parts) < 2:
            return await interaction.response.send_message("❌ Give me at least two options separated by commas.", ephemeral=True)
        await interaction.response.send_message(f"🤔 I choose... **{random.choice(parts)}**!", allowed_mentions=discord.AllowedMentions.none())


class _PrefixResponse:
    def __init__(self, ctx: "PrefixContext"):
        self.ctx = ctx
        self._done = False

    def is_done(self):
        return self._done

    async def defer(self, **_):
        self._done = True

    async def send_message(self, content=None, *, embed=None, view=None, ephemeral=False, allowed_mentions=None, **_):
        kwargs = {k: v for k, v in (("content", content), ("embed", embed), ("view", view), ("allowed_mentions", allowed_mentions)) if v is not None}
        sent = await self.ctx.channel.send(**kwargs)
        self.ctx.sent = sent
        self._done = True


class _PrefixFollowup:
    def __init__(self, ctx: "PrefixContext"):
        self.ctx = ctx

    async def send(self, content=None, *, embed=None, view=None, wait=False, ephemeral=False, allowed_mentions=None, **_):
        kwargs = {k: v for k, v in (("content", content), ("embed", embed), ("view", view), ("allowed_mentions", allowed_mentions)) if v is not None}
        sent = await self.ctx.channel.send(**kwargs)
        self.ctx.sent = sent
        return sent


class PrefixContext:
    def __init__(self, message: discord.Message):
        self.message = message
        self.guild = message.guild
        self.channel = message.channel
        self.user = message.author
        self.sent = None
        self.response = _PrefixResponse(self)
        self.followup = _PrefixFollowup(self)

    async def original_response(self):
        return self.sent

    async def edit_original_response(self, **kwargs):
        if self.sent:
            await self.sent.edit(**kwargs)


_ALIASES = {"ship": "ship", "choose": "choose", "cat": "cat", "dog": "dog", "meme": "meme", "joke": "joke", "fact": "fact"}


async def on_message(message: discord.Message) -> bool:
    """Count a member's message. Returns True if it also earned XP."""
    if message.guild is None or message.author.bot:
        return False
    key = (message.guild.id, message.author.id)
    now = message.created_at.timestamp()
    with _db_lock:
        _db.execute(
            """INSERT INTO message_counts (guild_id, user_id, total, xp, last_xp_at)
               VALUES (?, ?, 1, 1, ?)
               ON CONFLICT(guild_id, user_id) DO UPDATE SET
                   total = total + 1,
                   xp = xp + (excluded.last_xp_at - last_xp_at >= ?),
                   last_xp_at = CASE WHEN excluded.last_xp_at - last_xp_at >= ?
                                     THEN excluded.last_xp_at ELSE last_xp_at END""",
            (*key, now, XP_COOLDOWN_SECONDS, XP_COOLDOWN_SECONDS),
        )
        row = _db.execute(
            "SELECT last_xp_at FROM message_counts WHERE guild_id=? AND user_id=?", key
        ).fetchone()
        _db.commit()
    scan = _active_scans.get(message.guild.id)
    if scan and message.created_at >= scan["cutoff"]:
        scan["live"][message.author.id] += 1
    return row[0] == now


def _store_scan(guild_id: int, totals: Counter, minutes: dict) -> None:
    """Replace message totals. XP from a scan can raise a member's XP, never lower it."""
    with _db_lock, _db:
        _db.execute("UPDATE message_counts SET total = 0 WHERE guild_id=?", (guild_id,))
        _db.executemany(
            """INSERT INTO message_counts (guild_id, user_id, total, xp) VALUES (?, ?, ?, ?)
               ON CONFLICT(guild_id, user_id) DO UPDATE SET
                   total = excluded.total, xp = MAX(xp, excluded.xp)""",
            [(guild_id, user_id, total, len(minutes.get(user_id, ())))
             for user_id, total in totals.items()],
        )


async def _scan_guild_history(guild: discord.Guild, status: discord.Message) -> tuple[int, int]:
    """Rebuild totals from accessible text-channel history, then include live messages."""
    cutoff = discord.utils.utcnow()
    live_counts = Counter()
    _active_scans[guild.id] = {"cutoff": cutoff, "live": live_counts}
    totals = Counter()
    minutes = {}
    skipped = 0
    channels = list(guild.text_channels) + list(guild.threads)
    try:
        for index, channel in enumerate(channels, start=1):
            me = guild.me
            if me is None or not channel.permissions_for(me).read_message_history:
                skipped += 1
                continue
            try:
                async for old_message in channel.history(limit=None, before=cutoff):
                    if not old_message.author.bot:
                        totals[old_message.author.id] += 1
                        minute = int(old_message.created_at.timestamp() // XP_COOLDOWN_SECONDS)
                        minutes.setdefault(old_message.author.id, set()).add(minute)
            except (discord.Forbidden, discord.NotFound):
                skipped += 1
            except discord.HTTPException:
                skipped += 1

            if index % 5 == 0:
                try:
                    await status.edit(content=f"🔎 Scanning message history… checked {index}/{len(channels)} channels.")
                except discord.HTTPException:
                    pass

        totals.update(live_counts)
        _store_scan(guild.id, totals, minutes)
        return sum(totals.values()), skipped
    finally:
        _active_scans.pop(guild.id, None)


async def handle_prefix(message: discord.Message, command: str, args: list, privileged: bool = False) -> bool:
    if message.guild is None:
        return False

    cmd = _ALIASES.get(command.lower(), command.lower())
    if cmd in ("leaderboard", "lb", "messages", "top"):
        if args and args[0].lower() == "scan":
            if not (privileged or message.author.guild_permissions.manage_guild):
                await message.channel.send("❌ **Access Denied:** Only server managers can scan chat history.")
                return True
            if message.guild.id in _active_scans:
                await message.channel.send("A history scan is already running in this server.")
                return True

            status = await message.channel.send("🔎 Starting a scan of accessible server text-channel history. This may take a while.")
            try:
                total, skipped = await _scan_guild_history(message.guild, status)
                note = f" Skipped {skipped} channels without readable history." if skipped else ""
                await status.edit(content=f"✅ History scan complete: indexed **{total:,}** messages.{note}")
            except discord.HTTPException as exc:
                await status.edit(content=f"❌ Could not complete the history scan: {str(exc)[:250]}")
            return True

        with _db_lock:
            rows = _db.execute(
                "SELECT user_id, total, xp FROM message_counts WHERE guild_id=? ORDER BY xp DESC, total DESC, user_id ASC LIMIT 10",
                (message.guild.id,),
            ).fetchall()
        if not rows:
            await message.channel.send("No message activity has been recorded yet. A server manager can run `!v leaderboard scan` to count accessible chat history.")
            return True

        import levels  # imported here because levels.py imports this module
        medals = ("🥇", "🥈", "🥉")
        lines = []
        for rank, (user_id, total, xp) in enumerate(rows, start=1):
            member = message.guild.get_member(user_id)
            name = member.mention if member else f"<@{user_id}>"
            marker = medals[rank - 1] if rank <= len(medals) else f"`{rank}.`"
            lines.append(f"{marker} {name} — level **{levels.level_for_xp(xp)}** • {total:,} messages")

        embed = discord.Embed(
            title=f"📨 {message.guild.name} — Level Leaderboard",
            description="\n".join(lines),
            color=discord.Color.blurple(),
        )
        embed.set_footer(text="Counts exclude bots and include history only after a manager runs the scan.")
        await message.channel.send(embed=embed)
        return True

    if not _COMMANDS or cmd not in _COMMANDS:
        return False

    args = list(args)
    try:
        if cmd == "ship":
            if len(args) < 1:
                raise ValueError("Usage: !v ship @member [@member]")
            first = message.guild.get_member(int(args[0].strip("<@!>"))) if args[0].strip("<@!>").isdigit() else None
            second = None
            if len(args) > 1:
                second_id = args[1].strip("<@!>")
                second = message.guild.get_member(int(second_id)) if second_id.isdigit() else None
            if not first:
                raise ValueError("Member not found")
            return await _COMMANDS[cmd].callback(PrefixContext(message), first=first, second=second)

        if cmd == "choose":
            return await _COMMANDS[cmd].callback(PrefixContext(message), options=" ".join(args))

        return await _COMMANDS[cmd].callback(PrefixContext(message))
    except Exception as exc:
        await message.channel.send(f"❌ {exc}")
        return True


async def handle_prefix_command(message: discord.Message, command: str, args: list) -> None:
    await handle_prefix(message, command, args)


def safewin(value: str = "win"):
    """Keep the bot non-gambling and deterministic when a win result is requested."""
    return value if value.lower() in {"win", "winner", "victory"} else value
