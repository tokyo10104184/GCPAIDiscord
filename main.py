import discord
from discord import app_commands
from discord.ext import commands
import os
import sqlite3
from openai import AsyncOpenAI
from dotenv import load_dotenv

# 環境変数の読み込み
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
OPENROUTER_API_KEY = os.getenv('OPENROUTER_API_KEY')
# ユーザー指定のモデル (存在しない場合は 'google/gemma-7b-it:free' などに変更してください)
MODEL_NAME = "gpt-oss-120b:free" 

# OpenRouterクライアントの設定
client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
)

# Discord Botの設定
intents = discord.Intents.default()
intents.message_content = True # メッセージ内容を読み取る権限
bot = commands.Bot(command_prefix="!", intents=intents)

# データベースのセットアップ (チャンネル設定の保存用)
DB_PATH = "bot_settings.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS active_channels (channel_id INTEGER PRIMARY KEY)''')
    conn.commit()
    conn.close()

def is_channel_active(channel_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT 1 FROM active_channels WHERE channel_id=?", (channel_id,))
    result = c.fetchone()
    conn.close()
    return result is not None

def toggle_channel_status(channel_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    if is_channel_active(channel_id):
        c.execute("DELETE FROM active_channels WHERE channel_id=?", (channel_id,))
        status = False
    else:
        c.execute("INSERT INTO active_channels (channel_id) VALUES (?)", (channel_id,))
        status = True
    conn.commit()
    conn.close()
    return status

# 起動時のイベント
@bot.event
async def on_ready():
    init_db()
    print(f'Logged in as {bot.user} (ID: {bot.user.id})')
    try:
        synced = await bot.tree.sync()
        print(f'Synced {len(synced)} commands')
    except Exception as e:
        print(f'Failed to sync commands: {e}')

# /channel コマンドの実装
@bot.tree.command(name="channel", description="このチャンネルでの常時応答モードを切り替えます")
async def channel_toggle(interaction: discord.Interaction):
    status = toggle_channel_status(interaction.channel_id)
    if status:
        await interaction.response.send_message(f"✅ このチャンネルでの常時応答モードを **ON** にしました。メンションなしでも返信します。")
    else:
        await interaction.response.send_message(f"🚫 このチャンネルでの常時応答モードを **OFF** にしました。今後はメンションされた時のみ返信します。")

# メッセージ受信時のイベント
@bot.event
async def on_message(message):
    # 自分自身のメッセージは無視
    if message.author == bot.user:
        return

    # 条件チェック: メンションされた OR 常時応答チャンネルである
    is_mentioned = bot.user in message.mentions
    is_active_channel = is_channel_active(message.channel.id)

    if is_mentioned or is_active_channel:
        # メンション部分を削除してクリーンなテキストを取得（オプション）
        prompt = message.content.replace(f'<@{bot.user.id}>', '').strip()
        
        if not prompt:
            return # 空メッセージは無視

        async with message.channel.typing():
            try:
                # OpenRouter API呼び出し
                completion = await client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=[
                        {"role": "system", "content": "あなたは役に立つAIアシスタントです。"},
                        {"role": "user", "content": prompt}
                    ]
                )
                
                response_text = completion.choices[0].message.content

                # Discordの2000文字制限対策（分割送信）
                if len(response_text) > 2000:
                    for i in range(0, len(response_text), 2000):
                        await message.reply(response_text[i:i+2000])
                else:
                    await message.reply(response_text)

            except Exception as e:
                error_msg = f"エラーが発生しました: {str(e)}"
                print(error_msg)
                await message.reply("申し訳ありません。AIの処理中にエラーが発生しました。")

bot.run(DISCORD_TOKEN)
