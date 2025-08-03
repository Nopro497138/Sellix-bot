import discord
from discord.ext import commands
import os
import json
import hmac
import hashlib
import asyncio
from flask import Flask, request, abort
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID"))
SELLIX_SECRET = os.getenv("SELLIX_SECRET")

intents = discord.Intents.default()
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

with open("products.json") as f:
    products = json.load(f)

try:
    with open("users.json") as f:
        user_data = json.load(f)
except FileNotFoundError:
    user_data = {}

def save_user_data():
    with open("users.json", "w") as f:
        json.dump(user_data, f, indent=4)

def verify_signature(request):
    signature = request.headers.get("Sellix-Signature")
    if signature is None:
        return False
    computed = hmac.new(SELLIX_SECRET.encode(), request.data, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature)

app = Flask(__name__)

@app.route("/webhook", methods=["POST"])
def webhook():
    if not verify_signature(request):
        abort(401)

    data = request.json
    product_id = data["data"]["product_id"]
    buyer_discord = data["data"]["customer"].get("discord")

    if buyer_discord is None:
        return "Discord ID missing", 400

    product_key = None
    for key, prod in products.items():
        if prod["sellix_product_id"] == product_id:
            product_key = key
            break

    if product_key is None:
        return "Product not found", 404

    async def handle_purchase():
        guild = bot.get_guild(GUILD_ID)
        member = guild.get_member(int(buyer_discord))
        if member is None:
            print(f"User {buyer_discord} not found")
            return

        user_id = str(member.id)
        user_data[user_id] = user_data.get(user_id, 0) + 1
        save_user_data()

        role_customer = discord.utils.get(guild.roles, name="Customer")
        role_big_buyer = discord.utils.get(guild.roles, name="Big Buyer")

        if user_data[user_id] >= 1 and role_customer not in member.roles:
            await member.add_roles(role_customer)
        if user_data[user_id] >= 5 and role_big_buyer not in member.roles:
            await member.add_roles(role_big_buyer)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_messages=True),
        }
        channel_name = f"session-{member.name}".lower().replace(" ", "-")
        existing = discord.utils.get(guild.channels, name=channel_name)
        if existing:
            await member.send(f"Your private session channel already exists: {existing.mention}")
        else:
            channel = await guild.create_text_channel(
                name=channel_name,
                overwrites=overwrites,
                reason="Created private channel for purchase"
            )
            await member.send(f"Your private session channel has been created: {channel.mention}")

    asyncio.run_coroutine_threadsafe(handle_purchase(), bot.loop)
    return "OK", 200

if __name__ == "__main__":
    bot.loop.create_task(bot.start(DISCORD_TOKEN))
    app.run(host="0.0.0.0", port=5000)