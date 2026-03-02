import discord
from discord.ext import commands
from discord.ui import View, Button, Select
import datetime
import asyncio
import os

# Настройки бота
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

# ID из вашего сервера (можно оставить в коде, они не секретные)
TICKET_PANEL_CHANNEL_ID = 1477835412012793856  # Канал для панели
TICKET_CATEGORY_ID = 1477835280315842792      # Категория для тикетов

# Роли персонала (ID ролей, не секретные)
STAFF_ROLES = [
    1477825566408310974,  # Модератор
    1477828939551473786,  # Администратор
    1477827609927745677,  # Роль 1
    1477827889557672106,  # Роль 2
    1477729837597720607,  # Роль 3
    1477828744390512711,  # Роль 4
]

# Хранилище активных тикетов
active_tickets = {}

class TicketSelect(Select):
    """Выпадающее меню для выбора типа тикета"""
    def __init__(self):
        options = [
            discord.SelectOption(label="👤 Жалоба на игроков", value="player", description="Пожаловаться на другого игрока"),
            discord.SelectOption(label="🛡️ Жалоба на модерацию", value="moder", description="Пожаловаться на действия модератора"),
            discord.SelectOption(label="🔧 Технические неполадки", value="tech", description="Проблемы с ботами, баги"),
            discord.SelectOption(label="❓ Другой вопрос", value="other", description="Все остальные вопросы")
        ]
        super().__init__(placeholder="📋 Выберите категорию обращения...", min_values=1, max_values=1, options=options)
    
    async def callback(self, interaction: discord.Interaction):
        await create_ticket(interaction, self.values[0])

class TicketPanelView(View):
    """Панель создания тикетов (всегда активна)"""
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())

class TicketControlView(View):
    """Панель управления тикетом"""
    def __init__(self, ticket_owner_id: int):
        super().__init__(timeout=None)
        self.ticket_owner_id = ticket_owner_id
        self.is_accepted = False
        self.accepted_by = None
    
    def is_staff(self, user: discord.Member) -> bool:
        """Проверка, является ли пользователь персоналом"""
        for role_id in STAFF_ROLES:
            if user.get_role(role_id):
                return True
        return False
    
    def can_close(self, user: discord.Member) -> bool:
        """Проверка права на закрытие тикета"""
        return (user.id == self.ticket_owner_id or self.is_staff(user) or user == bot.user)
    
    @discord.ui.button(label="✅ Принять тикет", style=discord.ButtonStyle.success, custom_id="accept_ticket")
    async def accept_ticket(self, interaction: discord.Interaction, button: Button):
        """Принятие тикета (только для персонала)"""
        if not self.is_staff(interaction.user):
            await interaction.response.send_message("❌ Только персонал может принимать тикеты!", ephemeral=True)
            return
        
        if self.is_accepted:
            await interaction.response.send_message(f"❌ Тикет уже принят {self.accepted_by.mention}", ephemeral=True)
            return
        
        self.is_accepted = True
        self.accepted_by = interaction.user
        button.disabled = True
        await interaction.message.edit(view=self)
        
        embed = discord.Embed(
            title="✅ Тикет принят в обработку",
            description=f"Администратор {interaction.user.mention} принял тикет в обработку",
            color=discord.Color.green(),
            timestamp=datetime.datetime.now()
        )
        await interaction.channel.send(embed=embed)
        await interaction.response.send_message("✅ Вы приняли тикет в обработку", ephemeral=True)
    
    @discord.ui.button(label="🔒 Закрыть тикет", style=discord.ButtonStyle.danger, custom_id="close_ticket")
    async def close_ticket(self, interaction: discord.Interaction, button: Button):
        """Закрытие тикета (доступно создателю и персоналу)"""
        if not self.can_close(interaction.user):
            await interaction.response.send_message("❌ У вас нет прав для закрытия тикета!", ephemeral=True)
            return
        
        await interaction.response.send_message("🔒 Тикет будет закрыт через 5 секунд...")
        await asyncio.sleep(5)
        await interaction.channel.delete()

async def create_ticket(interaction: discord.Interaction, ticket_type: str):
    """Создание нового тикета"""
    try:
        guild = interaction.guild
        user = interaction.user
        category = guild.get_channel(TICKET_CATEGORY_ID)
        
        if not category:
            await interaction.response.send_message("❌ Категория для тикетов не найдена!", ephemeral=True)
            return
        
        for channel in category.channels:
            if channel.name.endswith(f"-{user.name.lower()}") and isinstance(channel, discord.TextChannel):
                await interaction.response.send_message(f"❌ У вас уже есть тикет: {channel.mention}", ephemeral=True)
                return
        
        type_names = {"player": "жалоба-игрок", "moder": "жалоба-модер", "tech": "технический", "other": "вопрос"}
        channel_name = f"{type_names.get(ticket_type, 'тикет')}-{user.name.lower()}"
        
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        
        staff_mentions = []
        for role_id in STAFF_ROLES:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
                staff_mentions.append(role.mention)
        
        channel = await guild.create_text_channel(
            name=channel_name,
            category=category,
            overwrites=overwrites,
            topic=f"Тикет от {user.name} | Тип: {ticket_type}"
        )
        
        active_tickets[channel.id] = {"user_id": user.id, "type": ticket_type}
        control_view = TicketControlView(user.id)
        
        type_desc = {
            "player": "👤 Жалоба на игроков",
            "moder": "🛡️ Жалоба на модерацию",
            "tech": "🔧 Технические неполадки",
            "other": "❓ Другой вопрос"
        }
        
        embed = discord.Embed(
            title="🎫 Новый тикет создан",
            description=f"**Здравствуйте, {user.mention}!**\n\n"
                       f"**Категория:** {type_desc.get(ticket_type, 'Неизвестно')}\n\n"
                       f"Опишите вашу проблему подробно. Наши сотрудники скоро ответят вам.\n\n"
                       f"**Доступные действия:**\n"
                       f"• **✅ Принять тикет** - только для персонала\n"
                       f"• **🔒 Закрыть тикет** - для создателя и персонала",
            color=discord.Color.blue(),
            timestamp=datetime.datetime.now()
        )
        embed.set_footer(text="Спасибо за обращение!")
        
        await channel.send(
            content=f"{user.mention} {' '.join(staff_mentions)}",
            embed=embed,
            view=control_view
        )
        
        await interaction.response.send_message(f"✅ Тикет создан: {channel.mention}", ephemeral=True)
        
    except Exception as e:
        await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)

@bot.event
async def on_ready():
    print(f"✅ Бот {bot.user} запущен!")
    print(f"📁 Категория тикетов ID: {TICKET_CATEGORY_ID}")
    print(f"👥 STAFF ролей: {len(STAFF_ROLES)}")
    
    bot.add_view(TicketPanelView())
    
    for channel_id, data in active_tickets.items():
        channel = bot.get_channel(channel_id)
        if channel:
            bot.add_view(TicketControlView(data["user_id"]))

@bot.command()
@commands.has_permissions(administrator=True)
async def setup(ctx):
    """Создание панели тикетов"""
    embed = discord.Embed(
        title="🎫 Система поддержки",
        description="Добро пожаловать в систему тикетов!\n\n"
                   "**Выберите категорию обращения:**\n"
                   "👤 **Жалоба на игроков** - нарушение правил игроками\n"
                   "🛡️ **Жалоба на модерацию** - действия модераторов\n"
                   "🔧 **Технические неполадки** - баги, проблемы с ботами\n"
                   "❓ **Другой вопрос** - все остальное\n\n"
                   "После выбора будет создан приватный канал.",
        color=discord.Color.blue()
    )
    embed.set_footer(text="Меню всегда активно - можно создавать сколько угодно тикетов")
    
    await ctx.send(embed=embed, view=TicketPanelView())
    await ctx.message.delete()

@bot.command()
@commands.has_permissions(administrator=True)
async def add_user(ctx, user: discord.Member):
    """Добавить пользователя в тикет"""
    if ctx.channel.category_id != TICKET_CATEGORY_ID:
        await ctx.send("❌ Команда работает только в каналах тикетов!")
        return
    
    await ctx.channel.set_permissions(user, read_messages=True, send_messages=True)
    await ctx.send(f"✅ {user.mention} добавлен в тикет.")

@bot.command()
@commands.has_permissions(administrator=True)
async def remove_user(ctx, user: discord.Member):
    """Удалить пользователя из тикета"""
    if ctx.channel.category_id != TICKET_CATEGORY_ID:
        await ctx.send("❌ Команда работает только в каналах тикетов!")
        return
    
    await ctx.channel.set_permissions(user, overwrite=None)
    await ctx.send(f"✅ {user.mention} удален из тикета.")

@bot.command()
@commands.has_permissions(administrator=True)
async def rename_ticket(ctx, *, new_name: str):
    """Переименовать тикет"""
    if ctx.channel.category_id != TICKET_CATEGORY_ID:
        await ctx.send("❌ Команда работает только в каналах тикетов!")
        return
    
    await ctx.channel.edit(name=new_name)
    await ctx.send(f"✅ Канал переименован в: {new_name}")

# Запуск бота с токеном из переменных окружения
if __name__ == "__main__":
    token = os.getenv('DISCORD_BOT_TOKEN')
    if not token:
        print("❌ Ошибка: Не найден токен бота!")
        print("📌 Установите переменную окружения DISCORD_BOT_TOKEN")
        print("Или создайте файл .env с токеном")
        exit(1)
    
    bot.run(token)