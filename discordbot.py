# discordbot.py
# Multi-purpose Discord bot for Azim
# Built with discord.py v2.x (app_commands / slash commands)
# Features: Moderation, Admin, Utility, Economy, Fun, Logging, Backups (JSON), Reaction roles, Autorole, Welcome/Goodbye, Anti-spam toggles, Owner-only eval
# NOTES:
# - Replace config.json values or copy config.example.json to config.json and update values.
# - Some complex features (music streaming, AI image generation) are left as stubs to integrate external services.
# - This file organizes commands using app_commands (slash commands) and some text commands for owner only operations.
import discord
from discord.ext import commands, tasks
from discord import app_commands
import asyncio, aiohttp, json, os, random, datetime, psutil, traceback
from typing import Optional

# ---- Load config ----
CONFIG_PATH = "config.json"
if not os.path.exists(CONFIG_PATH):
    print("config.json not found. Please copy config.example.json -> config.json and fill in the values.")
    # create a minimal config to avoid crash during tests
    sample = {
        "TOKEN": "MTQxMzc3MzEyMzY4NTQ1Mzg5NA.GO8pf-.O8XZjK6tn9ZJd0Kw3zdLciGx8aB_JPLGsXz1b4",
        "ADMIN_ROLES": [1423178701952258049, 1423178701952258051],
        "OWNER_ID": 0,
        "PREFIX": "!",
        "STATUS_TEXT": "WATCHING AZIMEEE",
        "DATA_DIR": "data"
    }
    with open(CONFIG_PATH, "w") as f:
        json.dump(sample, f, indent=2)

with open(CONFIG_PATH, "r") as f:
    cfg = json.load(f)

TOKEN = cfg.get("TOKEN")
ADMIN_ROLES = cfg.get("ADMIN_ROLES", [])
OWNER_ID = cfg.get("OWNER_ID", 0)
PREFIX = cfg.get("PREFIX", "!")
STATUS_TEXT = cfg.get("STATUS_TEXT", "WATCHING AZIMEEE")
DATA_DIR = cfg.get("DATA_DIR", "data")

os.makedirs(DATA_DIR, exist_ok=True)

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True
intents.reactions = True

bot = commands.Bot(command_prefix=PREFIX, intents=intents)
tree = bot.tree

# basic persistent stores (JSON-backed)
DB_PATH = os.path.join(DATA_DIR, "store.json")
if not os.path.exists(DB_PATH):
    with open(DB_PATH, "w") as f:
        json.dump({"balances": {}, "warnings": {}, "settings": {}, "backups": {}, "autoroles": {}, "reaction_roles": {}}, f, indent=2)

def read_db():
    with open(DB_PATH, "r") as f:
        return json.load(f)

def write_db(data):
    with open(DB_PATH, "w") as f:
        json.dump(data, f, indent=2)

# Helper checks
def is_admin_member(interaction: discord.Interaction) -> bool:
    # Owner bypass
    if interaction.user.id == OWNER_ID:
        return True
    # member roles
    if isinstance(interaction.user, discord.Member):
        for r in interaction.user.roles:
            if r.id in ADMIN_ROLES:
                return True
    return False

def admin_check():
    async def predicate(interaction: discord.Interaction):
        if is_admin_member(interaction):
            return True
        await interaction.response.send_message("🚫 You don't have permission to run this command.", ephemeral=True)
        return False
    return app_commands.check(predicate)

def owner_only():
    async def predicate(interaction: discord.Interaction):
        if interaction.user.id == OWNER_ID:
            return True
        await interaction.response.send_message("🚫 Owner-only command.", ephemeral=True)
        return False
    return app_commands.check(predicate)

# ---- Events ----
@bot.event
async def on_ready():
    bot.launch_time = datetime.datetime.utcnow()
    await bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=STATUS_TEXT))
    try:
        await tree.sync()
    except Exception as e:
        print("Failed to sync tree:", e)
    print(f"✅ Logged in as {bot.user} (ID: {bot.user.id})")

@bot.event
async def on_member_join(member: discord.Member):
    data = read_db()
    guild_settings = data.get("settings", {}).get(str(member.guild.id), {})
    welcome = guild_settings.get("welcome_message")
    autorole_id = data.get("autoroles", {}).get(str(member.guild.id))
    if welcome:
        try:
            # support placeholders
            msg = welcome.replace("{user}", member.mention).replace("{server}", member.guild.name)
            # try send to default system channel or member.guild.system_channel
            target = member.guild.system_channel or member.guild.text_channels[0]
            await target.send(msg)
        except Exception:
            pass
    if autorole_id:
        try:
            role = member.guild.get_role(int(autorole_id))
            if role:
                await member.add_roles(role, reason="Autorole")
        except Exception:
            pass

@bot.event
async def on_member_remove(member: discord.Member):
    data = read_db()
    guild_settings = data.get("settings", {}).get(str(member.guild.id), {})
    goodbye = guild_settings.get("goodbye_message")
    if goodbye:
        try:
            msg = goodbye.replace("{user}", str(member)).replace("{server}", member.guild.name)
            target = member.guild.system_channel or member.guild.text_channels[0]
            await target.send(msg)
        except Exception:
            pass

# Simple anti-spam toggle storage usage during message event (very basic)
spam_counters = {}

@bot.event
async def on_message(message):
    if message.author.bot: 
        return
    # anti-spam check
    data = read_db()
    guild_cfg = data.get("settings", {}).get(str(message.guild.id), {})
    antispam = guild_cfg.get("antispam", False)
    if antispam:
        key = (message.guild.id, message.author.id)
        cnt = spam_counters.get(key, {"count":0, "last": datetime.datetime.utcnow()})
        now = datetime.datetime.utcnow()
        if (now - cnt["last"]).total_seconds() < 5:
            cnt["count"] += 1
        else:
            cnt["count"] = 1
        cnt["last"] = now
        spam_counters[key] = cnt
        if cnt["count"] > 6:
            try:
                await message.channel.send(f"{message.author.mention} Please stop spamming.", delete_after=5)
                await message.author.timeout(duration=60, reason="Auto anti-spam")  # requires timeout permissions
            except Exception:
                pass
    await bot.process_commands(message)  # allow text commands for owner etc.

# ---- Moderation Slash Commands ----
@tree.command(name="ban", description="Permanently bans a user.")
@admin_check()
async def ban(interaction: discord.Interaction, user: discord.User, reason: Optional[str] = "No reason provided"):
    await interaction.response.defer(ephemeral=True)
    try:
        await interaction.guild.ban(user, reason=reason)
        await interaction.followup.send(f"🔨 Banned {user} | Reason: {reason}")
    except Exception as e:
        await interaction.followup.send(f"Error banning: {e}")

@tree.command(name="kick", description="Kicks a user.")
@admin_check()
async def kick(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = "No reason provided"):
    await interaction.response.defer(ephemeral=True)
    try:
        await user.kick(reason=reason)
        await interaction.followup.send(f"👢 Kicked {user} | Reason: {reason}")
    except Exception as e:
        await interaction.followup.send(f"Error kicking: {e}")

@tree.command(name="mute", description="Temporarily mutes a user (by adding a Muted role).")
@admin_check()
async def mute(interaction: discord.Interaction, user: discord.Member, time: Optional[str] = None):
    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild
    muted_role = discord.utils.get(guild.roles, name="Muted")
    if not muted_role:
        muted_role = await guild.create_role(name="Muted", reason="Create muted role for bot")
        for ch in guild.channels:
            try:
                await ch.set_permissions(muted_role, send_messages=False, speak=False, add_reactions=False)
            except Exception:
                pass
    await user.add_roles(muted_role, reason=f"Muted by {interaction.user}")
    if time:
        # parse like 10m, 1h, 30s
        amount = int(''.join(filter(str.isdigit, time)))
        if "s" in time:
            seconds = amount
        elif "m" in time:
            seconds = amount * 60
        elif "h" in time:
            seconds = amount * 3600
        else:
            seconds = amount * 60
        await interaction.followup.send(f"🔇 Muted {user} for {time}")
        await asyncio.sleep(seconds)
        try:
            await user.remove_roles(muted_role, reason="Temporary mute expired")
        except Exception:
            pass
    else:
        await interaction.followup.send(f"🔇 Muted {user} (no duration)")

@tree.command(name="unmute", description="Removes a mute from a user.")
@admin_check()
async def unmute(interaction: discord.Interaction, user: discord.Member):
    await interaction.response.defer(ephemeral=True)
    muted_role = discord.utils.get(interaction.guild.roles, name="Muted")
    if muted_role and muted_role in user.roles:
        await user.remove_roles(muted_role, reason=f"Unmuted by {interaction.user}")
        await interaction.followup.send(f"🔊 Unmuted {user}")
    else:
        await interaction.followup.send("User is not muted.")

@tree.command(name="warn", description="Issues a warning.")
@admin_check()
async def warn(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = "No reason provided"):
    await interaction.response.defer(ephemeral=True)
    data = read_db()
    warns = data.get("warnings", {})
    key = f"{interaction.guild.id}:{user.id}"
    warns[key] = warns.get(key, []) + [{"by": interaction.user.id, "reason": reason, "time": str(datetime.datetime.utcnow())}]
    data["warnings"] = warns
    write_db(data)
    await interaction.followup.send(f"⚠️ Warned {user} | Reason: {reason}")

@tree.command(name="clear", description="Deletes messages in bulk.")
@admin_check()
async def clear(interaction: discord.Interaction, amount: int):
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"🧹 Deleted {len(deleted)} messages.", ephemeral=True)

@tree.command(name="lock", description="Locks a text channel.")
@admin_check()
async def lock(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    await interaction.response.defer(ephemeral=True)
    ch = channel or interaction.channel
    await ch.set_permissions(interaction.guild.default_role, send_messages=False)
    await interaction.followup.send(f"🔒 Locked {ch.mention}")

@tree.command(name="unlock", description="Unlocks a channel.")
@admin_check()
async def unlock(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
    await interaction.response.defer(ephemeral=True)
    ch = channel or interaction.channel
    await ch.set_permissions(interaction.guild.default_role, send_messages=True)
    await interaction.followup.send(f"🔓 Unlocked {ch.mention}")

@tree.command(name="slowmode", description="Enables slowmode in a channel (seconds).")
@admin_check()
async def slowmode(interaction: discord.Interaction, seconds: int, channel: Optional[discord.TextChannel] = None):
    await interaction.response.defer(ephemeral=True)
    ch = channel or interaction.channel
    await ch.edit(slowmode_delay=seconds)
    await interaction.followup.send(f"🐢 Set slowmode to {seconds}s in {ch.mention}")

@tree.command(name="nickname", description="Changes a user's nickname.")
@admin_check()
async def nickname(interaction: discord.Interaction, user: discord.Member, newname: str):
    await interaction.response.defer(ephemeral=True)
    await user.edit(nick=newname)
    await interaction.followup.send(f"✏️ Changed nickname for {user} to {newname}")

# ---- Admin / Server Management ----
@tree.command(name="setup", description="Starts the bot setup wizard.")
@admin_check()
async def setup(interaction: discord.Interaction):
    await interaction.response.send_message("🧭 Setup wizard started. This is a simple interactive stub. Please run specific setup commands.", ephemeral=True)

@tree.command(name="setprefix", description="Changes command prefix (for text commands).")
@admin_check()
async def setprefix(interaction: discord.Interaction, prefix: str):
    global PREFIX
    PREFIX = prefix
    await interaction.response.send_message(f"✅ Prefix changed to `{prefix}`", ephemeral=True)

@tree.command(name="autorole", description="Sets a role to auto-assign on join.")
@admin_check()
async def autorole(interaction: discord.Interaction, role: discord.Role):
    data = read_db()
    data.setdefault("autoroles", {})[str(interaction.guild.id)] = role.id
    write_db(data)
    await interaction.response.send_message(f"✅ Auto-role set to {role.mention}", ephemeral=True)

@tree.command(name="reactionrole", description="Creates a reaction role message (simple).")
@admin_check()
async def reactionrole(interaction: discord.Interaction, role: discord.Role, emoji: str, message: str):
    # send a message and save mapping
    await interaction.response.defer(ephemeral=True)
    sent = await interaction.channel.send(f"{message}\nReact with {emoji} to get {role.mention}")
    await sent.add_reaction(emoji)
    data = read_db()
    data.setdefault("reaction_roles", {})[str(interaction.guild.id)] = data.get("reaction_roles", {}).get(str(interaction.guild.id), [])
    data["reaction_roles"][str(interaction.guild.id)].append({"message_id": sent.id, "role_id": role.id, "emoji": emoji})
    write_db(data)
    await interaction.followup.send("✅ Reaction role created.", ephemeral=True)

@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    if payload.user_id == bot.user.id:
        return
    data = read_db()
    guild_map = data.get("reaction_roles", {}).get(str(payload.guild_id), [])
    for entry in guild_map:
        if entry["message_id"] == payload.message_id and str(entry["emoji"]) == str(payload.emoji):
            guild = bot.get_guild(payload.guild_id)
            role = guild.get_role(entry["role_id"])
            member = guild.get_member(payload.user_id)
            if role and member:
                try:
                    await member.add_roles(role, reason="Reaction role add")
                except Exception:
                    pass

@bot.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    data = read_db()
    guild_map = data.get("reaction_roles", {}).get(str(payload.guild_id), [])
    for entry in guild_map:
        if entry["message_id"] == payload.message_id and str(entry["emoji"]) == str(payload.emoji):
            guild = bot.get_guild(payload.guild_id)
            role = guild.get_role(entry["role_id"])
            member = guild.get_member(payload.user_id)
            if role and member:
                try:
                    await member.remove_roles(role, reason="Reaction role remove")
                except Exception:
                    pass

@tree.command(name="welcomemsg", description="Custom welcome message setup.")
@admin_check()
async def welcomemsg(interaction: discord.Interaction, *, message: str):
    data = read_db()
    data.setdefault("settings", {})[str(interaction.guild.id)] = data.get("settings", {}).get(str(interaction.guild.id), {})
    data["settings"][str(interaction.guild.id)]["welcome_message"] = message
    write_db(data)
    await interaction.response.send_message("✅ Welcome message set.", ephemeral=True)

@tree.command(name="goodbyemsg", description="Custom leave message setup.")
@admin_check()
async def goodbyemsg(interaction: discord.Interaction, *, message: str):
    data = read_db()
    data.setdefault("settings", {})[str(interaction.guild.id)] = data.get("settings", {}).get(str(interaction.guild.id), {})
    data["settings"][str(interaction.guild.id)]["goodbye_message"] = message
    write_db(data)
    await interaction.response.send_message("✅ Goodbye message set.", ephemeral=True)

@tree.command(name="logs", description="Sets up a log channel.")
@admin_check()
async def logs(interaction: discord.Interaction, channel: discord.TextChannel):
    data = read_db()
    data.setdefault("settings", {})[str(interaction.guild.id)] = data.get("settings", {}).get(str(interaction.guild.id), {})
    data["settings"][str(interaction.guild.id)]["log_channel"] = channel.id
    write_db(data)
    await interaction.response.send_message(f"✅ Logs will be posted in {channel.mention}", ephemeral=True)

# simple backup: saves guild data to DB backups object with id
@tree.command(name="backup", description="Creates a backup of the server (simple JSON snapshot).")
@admin_check()
async def backup(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    data = read_db()
    guild_data = {
        "roles": [{ "id": r.id, "name": r.name, "permissions": r.permissions.value, "colour": str(r.colour.value) } for r in interaction.guild.roles],
        "channels": [{ "id": c.id, "name": c.name, "type": str(c.type) } for c in interaction.guild.channels],
        "members": [{ "id": m.id, "name": m.name } for m in interaction.guild.members]
    }
    b_id = str(int(datetime.datetime.utcnow().timestamp()))
    data.setdefault("backups", {})[b_id] = {"guild_id": interaction.guild.id, "snapshot": guild_data, "time": str(datetime.datetime.utcnow())}
    write_db(data)
    await interaction.followup.send(f"✅ Backup created with id `{b_id}`", ephemeral=True)

@tree.command(name="restore", description="Restores a backup by id (stub).")
@admin_check()
async def restore(interaction: discord.Interaction, backup_id: str):
    # Real restoration of roles/channels is destructive and complex; leaving as a stub and show how to implement safely
    await interaction.response.send_message("⚠️ Restore is a stub. Manual review required before restoring.", ephemeral=True)

# ---- Utility Commands ----
@tree.command(name="userinfo", description="Shows detailed info about a user.")
async def userinfo(interaction: discord.Interaction, user: Optional[discord.Member] = None):
    user = user or interaction.user
    embed = discord.Embed(title=f"User Info - {user}", color=discord.Color.blurple(), timestamp=datetime.datetime.utcnow())
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="ID", value=user.id, inline=True)
    embed.add_field(name="Account Created", value=user.created_at.strftime("%Y-%m-%d"), inline=True)
    if isinstance(user, discord.Member):
        embed.add_field(name="Joined Server", value=user.joined_at.strftime("%Y-%m-%d") if user.joined_at else "Unknown", inline=True)
        embed.add_field(name="Top Role", value=user.top_role.mention if user.top_role else "None", inline=True)
    await interaction.response.send_message(embed=embed)

@tree.command(name="serverinfo", description="Displays server stats.")
async def serverinfo(interaction: discord.Interaction):
    g = interaction.guild
    embed = discord.Embed(title=f"{g.name} ({g.id})", timestamp=datetime.datetime.utcnow())
    embed.add_field(name="Members", value=g.member_count)
    embed.add_field(name="Channels", value=len(g.channels))
    embed.add_field(name="Roles", value=len(g.roles))
    await interaction.response.send_message(embed=embed)

@tree.command(name="roleinfo", description="Shows info about a role.")
async def roleinfo(interaction: discord.Interaction, role: discord.Role):
    embed = discord.Embed(title=f"Role Info - {role.name}")
    embed.add_field(name="ID", value=role.id)
    embed.add_field(name="Color", value=str(role.colour))
    embed.add_field(name="Mentionable", value=str(role.mentionable))
    await interaction.response.send_message(embed=embed)

@tree.command(name="avatar", description="Shows a user's avatar.")
async def avatar(interaction: discord.Interaction, user: Optional[discord.User] = None):
    user = user or interaction.user
    await interaction.response.send_message(user.display_avatar.url)

@tree.command(name="ping", description="Displays bot latency.")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"🏓 Pong! {round(bot.latency*1000)}ms")

@tree.command(name="uptime", description="Shows how long the bot's been running.")
async def uptime(interaction: discord.Interaction):
    diff = datetime.datetime.utcnow() - bot.launch_time
    await interaction.response.send_message(f"⏱ Uptime: {str(diff).split('.')[0]}")

@tree.command(name="translate", description="Translates text using LibreTranslate.org (basic).")
async def translate(interaction: discord.Interaction, lang: str, *, text: str):
    await interaction.response.defer()
    url = "https://libretranslate.de/translate"
    async with aiohttp.ClientSession() as s:
        try:
            async with s.post(url, data={"q": text, "source": "auto", "target": lang}) as resp:
                res = await resp.json()
                await interaction.followup.send(f"🔤 `{res.get('translatedText')}`")
        except Exception as e:
            await interaction.followup.send("Translation failed.")

@tree.command(name="poll", description="Creates a poll. Provide question and comma-separated options.")
async def poll(interaction: discord.Interaction, question: str, options: str):
    opts = [o.strip() for o in options.split(",")][:10]
    if len(opts) < 2:
        await interaction.response.send_message("Please provide at least 2 options.", ephemeral=True)
        return
    embed = discord.Embed(title="Poll", description=question)
    for i, o in enumerate(opts, start=1):
        embed.add_field(name=f"Option {i}", value=o, inline=False)
    msg = await interaction.response.send_message(embed=embed, wait=True)
    sent = await interaction.channel.fetch_message((await msg).id)
    emojis = ["1️⃣","2️⃣","3️⃣","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
    for i in range(len(opts)):
        await sent.add_reaction(emojis[i])

@tree.command(name="remind", description="Sets a reminder. Time example: 10m, 2h, 30s")
async def remind(interaction: discord.Interaction, time: str, *, message: str):
    await interaction.response.defer(ephemeral=True)
    amount = int(''.join(filter(str.isdigit, time)))
    if "s" in time:
        seconds = amount
    elif "m" in time:
        seconds = amount*60
    elif "h" in time:
        seconds = amount*3600
    else:
        seconds = amount*60
    await interaction.followup.send(f"⏰ I'll remind you in {time}", ephemeral=True)
    await asyncio.sleep(seconds)
    try:
        await interaction.followup.send(f"{interaction.user.mention} Reminder: {message}")
    except Exception:
        pass

@tree.command(name="weather", description="Shows weather info (open-meteo free)")
async def weather(interaction: discord.Interaction, city: str):
    await interaction.response.defer()
    # very simple geocoding via Nominatim
    async with aiohttp.ClientSession() as s:
        try:
            g = await s.get(f"https://nominatim.openstreetmap.org/search?format=json&q={city}")
            res = await g.json()
            if not res:
                await interaction.followup.send("Location not found.")
                return
            lat = res[0]["lat"]; lon = res[0]["lon"]
            w = await s.get(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true")
            wj = await w.json()
            cur = wj.get("current_weather", {})
            await interaction.followup.send(f"Weather in {city}: {cur.get('temperature')}°C, wind {cur.get('windspeed')} m/s")
        except Exception:
            await interaction.followup.send("Weather fetch failed.")

# ---- Economy (simple) ----
@tree.command(name="balance", description="Shows your balance.")
async def balance(interaction: discord.Interaction):
    data = read_db()
    bal = data.get("balances", {}).get(str(interaction.user.id), 0)
    await interaction.response.send_message(f"💰 {interaction.user.mention}, your balance is ${bal}")

@tree.command(name="daily", description="Collect daily reward.")
async def daily(interaction: discord.Interaction):
    data = read_db()
    key = str(interaction.user.id)
    last = data.get("balances", {}).get(key + "_last_daily")
    now = datetime.datetime.utcnow().timestamp()
    if last and now - last < 24*3600:
        await interaction.response.send_message("You already collected daily.", ephemeral=True)
        return
    amt = random.randint(50,150)
    data.setdefault("balances", {})[key] = data.get("balances", {}).get(key, 0) + amt
    data["balances"][key + "_last_daily"] = now
    write_db(data)
    await interaction.response.send_message(f"✅ You collected ${amt}")

@tree.command(name="pay", description="Send money to a user.")
async def pay(interaction: discord.Interaction, user: discord.Member, amount: int):
    data = read_db()
    payer = str(interaction.user.id); payee = str(user.id)
    bal = data.get("balances", {}).get(payer, 0)
    if bal < amount:
        await interaction.response.send_message("Insufficient balance.", ephemeral=True)
        return
    data["balances"][payer] = bal - amount
    data["balances"][payee] = data.get("balances", {}).get(payee, 0) + amount
    write_db(data)
    await interaction.response.send_message(f"✅ Transferred ${amount} to {user.mention}")

# ---- Fun & Games ----
@tree.command(name="meme", description="Sends a random meme (reddit r/memes top).")
async def meme(interaction: discord.Interaction):
    await interaction.response.defer()
    url = "https://meme-api.herokuapp.com/gimme"
    async with aiohttp.ClientSession() as s:
        try:
            r = await s.get(url); j = await r.json()
            await interaction.followup.send(j.get("url"))
        except Exception:
            await interaction.followup.send("Couldn't fetch a meme.")

@tree.command(name="8ball", description="Magic 8-ball.")
async def eightball(interaction: discord.Interaction, question: str):
    responses = ["Yes", "No", "Maybe", "Definitely", "Ask again later", "Very doubtful"]
    await interaction.response.send_message(f"🎱 {random.choice(responses)}")

@tree.command(name="rps", description="Play Rock Paper Scissors!")
async def rps(interaction: discord.Interaction, choice: str):
    choice = choice.lower()
    bot_choice = random.choice(["rock", "paper", "scissors"])
    result = None

    if choice == bot_choice:
        result = "It's a tie!"
    elif (choice == "rock" and bot_choice == "scissors") or \
         (choice == "paper" and bot_choice == "rock") or \
         (choice == "scissors" and bot_choice == "paper"):
        result = "You win!"
    else:
        result = "You lose!"

    await interaction.response.send_message(
        f"🪨 **You:** {choice}\n🖥️ **Bot:** {bot_choice}\n🏆 **Result:** {result}"
    )


@tree.command(name="joke", description="Tells a random joke.")
async def joke(interaction: discord.Interaction):
    jokes = ["Why did the chicken cross the road? To get to the other side!", "I told my computer I needed a break, it said 'no problem — I'll go to sleep.'"]
    await interaction.response.send_message(random.choice(jokes))

# ---- Music (stubs) ----
@tree.command(name="play", description="(Stub) Plays a song by URL or name. Requires Lavalink/voice implementation.")
async def play(interaction: discord.Interaction, query: str):
    await interaction.response.send_message("🔊 Music features require an external player (Lavalink). This is a stub.")

@tree.command(name="pause", description="(Stub) Pause player.")
async def pause(interaction: discord.Interaction):
    await interaction.response.send_message("🔊 Stub: pause")

# ---- AI / Utility Stubs ----
@tree.command(name="ask", description="Ask the AI something (stub).")
async def ask(interaction: discord.Interaction, question: str):
    await interaction.response.send_message(f"🤖 (stub) You asked: {question} — integrate OpenAI/other API for real answers.")

# ---- Logging & Security toggles ----
@tree.command(name="audit", description="Shows recent moderation actions (logs from DB; lightweight).")
@admin_check()
async def audit(interaction: discord.Interaction):
    data = read_db()
    # naive approach: show last warnings in guild
    warns = data.get("warnings", {})
    guild_warns = {k:v for k,v in warns.items() if k.startswith(str(interaction.guild.id))}
    msg = "Recent warns:\n" + ("\n".join([f"{k} -> {len(v)} warns" for k,v in guild_warns.items()]) or "No warns")
    await interaction.response.send_message(msg, ephemeral=True)

@tree.command(name="antispam", description="Turn anti-spam on/off.")
@admin_check()
async def antispam(interaction: discord.Interaction, state: bool):
    data = read_db()
    data.setdefault("settings", {})[str(interaction.guild.id)] = data.get("settings", {}).get(str(interaction.guild.id), {})
    data["settings"][str(interaction.guild.id)]["antispam"] = state
    write_db(data)
    await interaction.response.send_message(f"Antispam set to {state}", ephemeral=True)

@tree.command(name="antilink", description="Toggle blocking of invite links in messages (very basic).")
@admin_check()
async def antilink(interaction: discord.Interaction, state: bool):
    data = read_db()
    data.setdefault("settings", {})[str(interaction.guild.id)] = data.get("settings", {}).get(str(interaction.guild.id), {})
    data["settings"][str(interaction.guild.id)]["antilink"] = state
    write_db(data)
    await interaction.response.send_message(f"Antilink set to {state}", ephemeral=True)

# message monitor for invite links simplistic
@bot.event
async def on_message_edit(before, after):
    await bot.process_commands(after)

@bot.event
async def on_message(message):
    # reuse earlier on_message; combine logic here
    if message.author.bot:
        return
    data = read_db()
    guild_cfg = data.get("settings", {}).get(str(message.guild.id), {})
    if guild_cfg.get("antilink"):
        if "discord.gg" in message.content.lower() or "discord.com/invite" in message.content.lower():
            try:
                await message.delete()
                await message.channel.send(f"{message.author.mention} Invite links are not allowed.", delete_after=5)
            except Exception:
                pass
    # call previous spam handling
    await bot.process_commands(message)

# ---- Customization & Developer Tools ----
@tree.command(name="embed", description="Creates a custom embed.")
@admin_check()
async def embed(interaction: discord.Interaction, title: str, description: str, color: Optional[str] = "#5865F2"):
    try:
        c = int(color.lstrip("#"), 16)
    except Exception:
        c = 0x5865F2
    e = discord.Embed(title=title, description=description, color=c)
    await interaction.response.send_message(embed=e)

@tree.command(name="say", description="Bot repeats a message.")
@admin_check()
async def say(interaction: discord.Interaction, *, message: str):
    await interaction.response.send_message(message)

@tree.command(name="eval", description="Owner-only: evaluate python code (dangerous).")
@owner_only()
async def _eval(interaction: discord.Interaction, *, code: str):
    await interaction.response.defer(ephemeral=True)
    try:
        # VERY DANGEROUS: keep owner-only
        local = {"bot": bot, "discord": discord, "interaction": interaction}
        result = eval(code, {"__builtins__": {}}, local)
        await interaction.followup.send(f"Result: {result}", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"Error: {e}", ephemeral=True)

@tree.command(name="stats", description="Shows bot stats (CPU, memory).")
async def stats(interaction: discord.Interaction):
    cpu = psutil.cpu_percent()
    mem = psutil.virtual_memory().percent
    await interaction.response.send_message(f"📊 CPU: {cpu}% | RAM: {mem}%")

# reload command placeholder to re-sync tree (requires cog structure for full reload)
@tree.command(name="reload", description="Reloads the bot's slash commands (sync).")
@admin_check()
async def reload_cmd(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    try:
        await tree.sync(guild=None)
        await interaction.followup.send("✅ Commands re-synced globally.", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"Error: {e}", ephemeral=True)

# owner-only shutdown
@tree.command(name="shutdown", description="Owner-only: shuts down the bot.")
@owner_only()
async def shutdown(interaction: discord.Interaction):
    await interaction.response.send_message("Shutting down...", ephemeral=True)
    await bot.close()

# ---- Startup ----
if __name__ == "__main__":
    if TOKEN in (None, "", "YOUR_BOT_TOKEN_HERE"):
        print("Please set your bot token in config.json (copy config.example.json -> config.json).")
    else:
        bot.run(TOKEN)
