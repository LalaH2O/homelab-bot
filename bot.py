import asyncio
import discord
import requests
import sqlite3
from rich import print
from dotenv import load_dotenv
from os import getenv
import embeds
import rich
from rich import print
from discord.ext import commands, tasks

from commands import (upimec, 
                      create_monitorc, 
                      proxmoxc, 
                      helpc, 
                      uptimekuma_available, # For debugging purpouses (.debug)
                      proxmox_available) # For debugging purpouses (.debug)
from proxmox import collect_and_store_vm_stats
    

    
load_dotenv()

DISCORD_TOKEN = getenv("DISCORD_TOKEN") or ""
N8N = getenv("N8N_URL") or ""

intents = discord.Intents.default()
intents.message_content = True

description = '''
Bot to controll my homelab
'''

bot = commands.Bot(command_prefix='/', description=description, intents=intents)

@tasks.loop(seconds=5)
async def periodic_task():
    try:
        await asyncio.to_thread(collect_and_store_vm_stats)
    except (RuntimeError, sqlite3.Error, ValueError, KeyError) as error:
        print(f"[red]VM stats collection failed: {error}")

@periodic_task.before_loop
async def before_periodic_task():
    await bot.wait_until_ready()
    
@bot.event
async def on_ready():
    # Tell the type checker that User is filled up at this point
    assert bot.user is not None

    print(f'[green]Logged in as {bot.user} (ID: {bot.user.id})')
    await bot.tree.sync()
    if not periodic_task.is_running():
        periodic_task.start()
    
@bot.tree.command(name="uptime")
async def uptime(interaction: discord.Interaction): await upimec(interaction.response.send_message)
    
@bot.tree.command(name="create_monitor")
async def create_monitor(interaction: discord.Interaction, name: str, url: str): await create_monitorc(interaction.response.send_message, name, url)
            
@bot.tree.command(name="proxmox")
async def proxmox(interaction: discord.Interaction, argument: str): await proxmoxc(interaction.response.send_message, argument)
            
@bot.tree.command(name="help")
async def help(interaction: discord.Interaction): await helpc(interaction.response.send_message)

@bot.event
async def on_message(message):
    
    rich.print(message)
    
    if message.author == bot.user: return

    if message.content == "!uptime": await upimec(message.channel.send)
    elif message.content.startswith("!proxmox") or message.content.startswith("!pm"): await proxmoxc(message.channel.send, message.content.removeprefix("!proxmox").removeprefix("!pm"))
    elif message.content == "!help": await helpc(message.channel.send)  
    
    if message.content.startswith("."):
        payload = {
            "message_id": str(message.id),
            "message": message.content,
            "created_at": message.created_at.isoformat(),

            "user_id": str(message.author.id),
            "username": message.author.name,

            "channel_id": str(message.channel.id),
            "channel_name": getattr(message.channel, "name", None),

            "server_id": str(message.guild.id) if message.guild else None,
            "server_name": message.guild.name if message.guild else None
    }

        requests.get(N8N, payload)
            
    if message.content == ".debug":
        msg = ""
        msg += f"{proxmox_available=}\n"
        msg += f"{uptimekuma_available=}\n"
        msg += f"{message=}\n"
        await message.channel.send(msg)

if __name__ == '__main__': bot.run(DISCORD_TOKEN)