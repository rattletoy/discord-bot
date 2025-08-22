from aiohttp import web
from pymongo import MongoClient
import os
import asyncio
import discord
from discord.ext import commands
from discord import app_commands, ui

MONGO_URI = os.getenv("MONGO_URI")
client = MongoClient(MONGO_URI)
db = client.loyaltyDB
punch_collection = db.punchcards

MAX_PUNCHES = 8
STAMP_IMAGES = [
    # 0 punches = empty card
    "https://cdn.discordapp.com/attachments/1402702527081877574/1407029765428215979/Untitled1534_20250814233145.png",
    # 1 punch
    "https://cdn.discordapp.com/attachments/1402702527081877574/1407029765843718285/Untitled1534_20250814233647.png",
    # 2 punches
    "https://cdn.discordapp.com/attachments/1402702527081877574/1407029766170869981/Untitled1534_20250814233658.png",
    # 3 punches
    "https://media.discordapp.net/attachments/1402702527081877574/1407029766472732683/Untitled1534_20250814233718.png",
    # 4 punches
    "https://media.discordapp.net/attachments/1402702527081877574/1407029766841962570/Untitled1534_20250814233730.png",
    # 5 punches
    "https://media.discordapp.net/attachments/1402702527081877574/1407029767227834528/Untitled1534_20250814233739.png",
    # 6 punches
    "https://media.discordapp.net/attachments/1402702527081877574/1407029767483560087/Untitled1534_20250814233752.png",
    # 7 punches
    "https://media.discordapp.net/attachments/1402702527081877574/1407029767768903811/Untitled1534_20250814233802.png",
    # 8 punches = full card
    "https://media.discordapp.net/attachments/1402702527081877574/1407029768058306590/Untitled1534_20250814233818.png"
]

def get_user_punches(user_id):
    """Return punches as an integer from MongoDB, 0 if missing or invalid."""
    data = punch_collection.find_one({"user_id": user_id})
    if not data:
        return 0
    punches = data.get("punches", 0)
    try:
        punches = int(punches)
    except (ValueError, TypeError):
        punches = 0
    return min(max(punches, 0), MAX_PUNCHES)

def set_user_punches(user_id, punches):
    """Save punches for a user in MongoDB, clamped to MAX_PUNCHES."""
    punches = min(max(int(punches), 0), MAX_PUNCHES)
    punch_collection.update_one(
        {"user_id": user_id},
        {"$set": {"punches": punches}},
        upsert=True
    )

def add_user_punch(user_id):
    """Add 1 punch to a user, up to MAX_PUNCHES, and return new total."""
    punches = get_user_punches(user_id)
    if punches < MAX_PUNCHES:
        punches += 1
        set_user_punches(user_id, punches)
    return punches

def get_card_image(user_id):
    """Return the card image corresponding exactly to the user's punches."""
    punches = get_user_punches(user_id)
    punches = min(punches, MAX_PUNCHES)
    return STAMP_IMAGES[punches]

intents = discord.Intents.default()
intents.members = True
intents.messages = True
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

VOUCH_ROLE_ID = 1385804680466137108
VOUCH_CHANNEL_ID = 1384332683328487464
QUEUE_CHANNEL_ID = 1384332725523054602
QUEUE_MANAGER_ROLE_ID = 1384328170211246191

@bot.tree.command(name="remind", description="send DM reminder to a user")
@app_commands.describe(user="User to remind")
async def remind(interaction: discord.Interaction, user: discord.Member):
    try:
        await user.send(f"please check your ticket {interaction.channel.mention} in discord.gg/sprinkles")
        await interaction.response.send_message(f"reminder sent to {user.mention}", ephemeral=True)
    except:
        await interaction.response.send_message("Could not DM this user.", ephemeral=True)

@bot.tree.command(name="vouch", description="Send vouch message")
@app_commands.describe(user="User to vouch")
async def vouch(interaction: discord.Interaction, user: discord.Member):
    message = (
        f"<a:001_ribbon1chubunie:1384247978625073183>"
        f"<a:001_ribbon2chubunie:1384248007830147145> {user.mention} ꒰ ♡ ꒱\n"
        "╭\n"
        "꒰ <a:001_wand:1384248210222219467> thnk you for your commission!! <a:0000lala:1384583242824548414>\n\n"
        f"pls vouch for m in <#{VOUCH_CHANNEL_ID}> pls let m know any minor changes you’d like before saying we cn close ticket <:__:1384707974919884920>\n\n"
        "<:__:1384708169120350209><:__:1384708182319956050>"
    )
    await interaction.channel.send(message)
    role = interaction.guild.get_role(VOUCH_ROLE_ID)
    if role:
        await user.add_roles(role)
    await interaction.response.send_message("role assigned.", ephemeral=True)

class StatusDropdown(ui.Select):
    def __init__(self, message: discord.Message):
        self.message = message
        options = [
            discord.SelectOption(label="noted ♡", emoji="<:A_bow:1326422864085389393>", value="noted ♡"),
            discord.SelectOption(label="processing ♡", emoji="<:A_bow:1326422864085389393>", value="processing ♡"),
            discord.SelectOption(label="completed ♡", emoji="<:A_bow:1326422864085389393>", value="completed ♡"),
        ]
        super().__init__(placeholder="status...", options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if not any(role.id == QUEUE_MANAGER_ROLE_ID for role in interaction.user.roles):
            await interaction.response.send_message("You don't have permission to change the status.", ephemeral=True)
            return

        new_status = self.values[0]
        content_lines = self.message.content.split("\n")
        content_lines[-1] = f"<a:tala_bow2:1384249240037101732> order status ୨୧ ﹕{new_status}"
        await self.message.edit(content="\n".join(content_lines), view=self.view)
        await interaction.response.defer()

class StatusView(ui.View):
    def __init__(self, message: discord.Message):
        super().__init__(timeout=None)
        self.add_item(StatusDropdown(message))

@bot.tree.command(name="queue", description="add an order to wl")
@app_commands.describe(
    user="user the order is for",
    order="order details",
    payment="amount",
    priority="yes/no"
)
async def queue(interaction: discord.Interaction, user: discord.Member, order: str, payment: str, priority: str):
    if not any(role.id == QUEUE_MANAGER_ROLE_ID for role in interaction.user.roles):
        await interaction.response.send_message("You don't have permission to use this command.", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=False)
    queue_channel = interaction.guild.get_channel(QUEUE_CHANNEL_ID)
    if queue_channel is None:
        await interaction.followup.send("Queue channel not found.")
        return

    message_content = (
        "<a:001_ribbon1chubunie:1384247978625073183>"
        "<a:001_ribbon2chubunie:1384248007830147145> order queue ꒰ ♡ ꒱\n╭\n"
        f"꒰ <a:001_wand:1384248210222219467> custmr ﹕ {user.mention}       ݁₊ .\n"
        f"꒰ <a:001_lock_crdballerina:1384248281005297777> tickt ﹕ {interaction.channel.mention}          ₊ .\n"
        f"꒰ <a:001_hrts:1384248430410334320>  ordr ﹕ {order}  ₊ .\n"
        f"꒰ <a:001_hrt:1384248169860431974>  paymnt ﹕ {payment}  ₊ .\n"
        f"꒰ <a:001_collarfluttershwy:1384248534085402706> pawriority ﹕ {priority} ₊ .\n\n"
        f"<a:tala_bow2:1384249240037101732> order status ୨୧ ﹕noted ♡"
    )

    message = await queue_channel.send(content=message_content)
    await message.edit(view=StatusView(message))
    await interaction.followup.send("**order added to wl!**")

class PaymentMethodView(ui.View):
    def __init__(self, user: discord.Member, amount: str, handler: str, link: str = None):
        super().__init__(timeout=None)
        self.user = user
        self.amount = amount
        self.handler = handler
        self.link = link
        methods = ["rbx", "btc", "ltc", "eth"]
        if handler == "hanna":
            methods.append("ca")
        else:
            methods.append("paypal")
        for method in methods:
            self.add_item(PaymentButton(user, amount, handler, method, link))

class PaymentButton(ui.Button):
    def __init__(self, user, amount, handler, method, link=None):
        super().__init__(label=method.lower(), style=discord.ButtonStyle.secondary)
        self.user = user
        self.amount = amount
        self.handler = handler
        self.method = method
        self.link = link

    async def callback(self, interaction: discord.Interaction):
        if self.method == "rbx":
            link_text = f"(game pass: {self.link})" if self.link else "(no link provided)"
            await interaction.response.send_message(
                f"<a:001_ribbon1chubunie:1384247978625073183>"
                f"<a:001_ribbon2chubunie:1384248007830147145> {self.user.mention} ꒰ ♡ ꒱\n"
                f"╭\n"
                f"꒰ <a:001_wand:1384248210222219467> **rbx**\n"
                f"{link_text}\n"
                f"total: {self.amount}\n"
                f"pls send screenshot ݁₊ .\n"
                f"╰ <:002:1384707650956296255>"
            )
        else:
            if self.method == "eth":
                addr = "0xDe7D92705B73F173694Ad02C8202EE3EA78896C9" if self.handler=="hanna" else "0x73eEA62306F5EFA16cFfEEA8900a3Ffa876EF00D"
                msg = f"pls send **{self.amount}** to **{addr}**\npls send etherscan  ݁₊ ."
            elif self.method == "btc":
                addr = "bc1qm5stz2n542qtlz00kwztda78qtdp5knt9j8883" if self.handler=="hanna" else "bc1qnfpl3qscvhxk4thvvvkxyjhwpf94tedj029qwf"
                msg = f"pls send **{self.amount}** to **{addr}**\npls send mempool  ݁₊ ."
            elif self.method == "ltc":
                addr = "LTKvAxnaFf7R5k1EVK1w626MqUdAxkfoLC" if self.handler=="hanna" else "LRqDFEskLPoPA3fqV5UUkQZq9DpiiYkXN2"
                msg = f"pls send **{self.amount}** to **{addr}**\npls send blockchair  ݁₊ ."
            elif self.method == "ca":
                msg = f"[${self.user.name}](https://cash.app/$puwppy) pls send **{self.amount}** as cashapp balance  ݁₊ ."
            elif self.method == "paypal":
                msg = f"[@sillykittie](https://paypal.me/sillykittie) pls send **{self.amount}** as fnf  ݁₊ ."

            await interaction.response.send_message(
                f"<a:001_ribbon1chubunie:1384247978625073183>"
                f"<a:001_ribbon2chubunie:1384248007830147145> {self.user.mention} ꒰ ♡ ꒱\n"
                f"╭\n"
                f"꒰ <a:001_wand:1384248210222219467> {msg}\n"
                f"╰ <:002:1384707650956296255>"
            )

class HandlerView(ui.View):
    def __init__(self, user: discord.Member, amount: str, link: str = None):
        super().__init__(timeout=None)
        self.user = user
        self.amount = amount
        self.link = link

    @ui.button(label="hanna", style=discord.ButtonStyle.secondary, emoji="<:cutes:1384248862465724485>")
    async def hanna(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            content="choose ur paymnt method ♡", 
            view=PaymentMethodView(self.user, self.amount, "hanna", self.link)
        )

    @ui.button(label="missy", style=discord.ButtonStyle.secondary, emoji="<:001_paw:1384248242782474364>")
    async def missy(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            content="choose ur paymnt method ♡",
            view=PaymentMethodView(self.user, self.amount, "missy", self.link)
        )

@bot.tree.command(name="payment", description="sends payment links")
@app_commands.describe(
    user="The customer",
    amount="Payment amount",
    link="Gamepass link (for RBX only, optional)"
)
async def payment(interaction: discord.Interaction, user: discord.Member, amount: str, link: str = None):
    await interaction.response.send_message(
        f"select your option ♡",
        view=HandlerView(user, amount, link),
        ephemeral=True
    )

@bot.tree.command(name="punch", description="add a punch to a user's loyalty card")
@app_commands.describe(user="the user to add a punch to")
async def punch(interaction: discord.Interaction, user: discord.Member):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("you do not have permission to use this command.", ephemeral=True)
        return

    punches = add_user_punch(user.id)
    await interaction.response.send_message(
        f"{user.mention} now has {punches}/{MAX_PUNCHES} punches!",
        ephemeral=False
    )

@bot.tree.command(name="set", description="set a user's punches")
@app_commands.describe(user="user", punches="number of punches")
async def set_punches(interaction: discord.Interaction, user: discord.Member, punches: int):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("you cannot use this.", ephemeral=True)
        return
    punches = min(max(punches, 0), MAX_PUNCHES)
    set_user_punches(user.id, punches)
    await interaction.response.send_message(f"{user.mention} now has {punches}/{MAX_PUNCHES} punches.")

@bot.tree.command(name="card", description="view your loyalty card")
async def card(interaction: discord.Interaction):
    punches = get_user_punches(interaction.user.id)
    img_url = STAMP_IMAGES[punches]

    embed = discord.Embed(
        title=f"{interaction.user.name}'s Loyalty Card",
        color=0xFFD8E9
    )
    embed.set_image(url=img_url)
    embed.set_footer(text=f"{punches}/{MAX_PUNCHES} punches")

    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} ({bot.user.id})")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash command(s).")
    except Exception as e:
        print(f"Failed to sync commands: {e}")

async def handle(request):
    return web.Response(text="Bot is running")

port = int(os.getenv("PORT", 8080))
app = web.Application()
app.add_routes([web.get('/', handle)])

async def main():
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    print(f"Web server running on port {port}")

    await bot.start(os.getenv("DISCORD_TOKEN"))

asyncio.run(main())