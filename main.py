import os
import sqlite3
import random
import asyncio
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0")) or None

WELCOME_CHANNEL_ID = 1578710553885417552
RECRUITMENT_CHANNEL_ID = 1578488546732417215
APPLICATION_CATEGORY_ID = 1578730760779730965
APPLICATION_LOG_CHANNEL_ID = 1578488711459373136
AFK_CHANNEL_ID = 1578488584489668618
SENIOR_CHANNEL_ID = 1578488594824171654

STAFF_ROLE_IDS = {
    1578488421419061358,
    1578488427043749960,
    1578488430625820682,
    1578488437336707184,
}
MP_ROLE_IDS = {
    1578488421419061358,
    1578488427043749960,
    1578488430625820682,
}
SENIOR_ROLE_IDS = {
    1578488421419061358,
    1578488427043749960,
    1578488430625820682,
}
MEMBER_ROLE_ID = 1578488473457918032

DB_PATH = "severov.sqlite3"
COLOR = discord.Color.from_rgb(30, 190, 180)

WELCOME_MESSAGES = [
    "Добро пожаловать в **Severov**! Осваивайся, знакомься с семьёй и уважай тех, кто рядом.",
    "Новый человек в **Severov**. Рады видеть тебя среди нас. Пусть пребывание в семье будет долгим и достойным.",
    "Сервер пополнился. Добро пожаловать в **Severov**! Изучи каналы и не стесняйся знакомиться.",
    "Приветствуем тебя в **Severov**. Здесь ценят команду, уважение и общее дело.",
    "Добро пожаловать в семью **Severov**! Хорошего онлайна и приятного общения.",
    "В **Severov** прибыл новый участник. Рады знакомству, располагайся!",
]

intents = discord.Intents.default()
intents.members = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS counters (
            name TEXT PRIMARY KEY, value INTEGER NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS afk (
            user_id INTEGER PRIMARY KEY, reason TEXT NOT NULL, since TEXT NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS applications (
            channel_id INTEGER PRIMARY KEY, app_no INTEGER NOT NULL,
            user_id INTEGER NOT NULL, created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
        )""")


def next_number(name):
    with db() as con:
        row = con.execute("SELECT value FROM counters WHERE name=?", (name,)).fetchone()
        value = (row["value"] if row else 0) + 1
        con.execute("INSERT OR REPLACE INTO counters(name,value) VALUES(?,?)", (name, value))
        return value


def has_any_role(member: discord.Member, role_ids: set[int]) -> bool:
    return any(role.id in role_ids for role in member.roles)


def staff_check(interaction: discord.Interaction) -> bool:
    return isinstance(interaction.user, discord.Member) and has_any_role(interaction.user, STAFF_ROLE_IDS)


def mp_check(interaction: discord.Interaction) -> bool:
    return isinstance(interaction.user, discord.Member) and has_any_role(interaction.user, MP_ROLE_IDS)


async def safe_dm(user: discord.abc.User, embed: discord.Embed):
    try:
        await user.send(embed=embed)
        return True
    except (discord.Forbidden, discord.HTTPException):
        return False


def base_embed(title: str, description: str = "") -> discord.Embed:
    e = discord.Embed(title=title, description=description, color=COLOR, timestamp=datetime.now(timezone.utc))
    e.set_footer(text="SEVEROV FAMILY")
    return e


async def get_text_channel(guild: discord.Guild, channel_id: int):
    channel = guild.get_channel(channel_id)
    if isinstance(channel, discord.TextChannel):
        return channel
    try:
        fetched = await guild.fetch_channel(channel_id)
        return fetched if isinstance(fetched, discord.TextChannel) else None
    except discord.HTTPException:
        return None


async def ensure_static_embeds(guild: discord.Guild):
    # AFK panel
    afk_channel = await get_text_channel(guild, AFK_CHANNEL_ID)
    if afk_channel:
        async for message in afk_channel.history(limit=30):
            if message.author == bot.user and message.embeds and message.embeds[0].title == "AFK | Список отсутствующих":
                break
        else:
            embed = base_embed("AFK | Список отсутствующих",
                "Здесь отображаются участники, которые временно отошли.\n\n"
                "**Как пользоваться:**\n"
                "• Нажми «Встать в AFK» и укажи причину.\n"
                "• Чтобы вернуться, нажми «Выйти с AFK».\n\n"
                "Список обновляется автоматически.")
            await afk_channel.send(embed=embed, view=AFKView())

    # Senior team panel
    await refresh_senior_panel(guild)


async def refresh_senior_panel(guild: discord.Guild):
    channel = await get_text_channel(guild, SENIOR_CHANNEL_ID)
    if not channel:
        return
    embed = base_embed("SEVEROV | Старший состав", "Актуальный список участников старшего состава.")
    members = [m for m in guild.members if has_any_role(m, SENIOR_ROLE_IDS) and not m.bot]
    members.sort(key=lambda m: m.display_name.casefold())
    if members:
        lines = []
        for m in members:
            roles = [r.mention for r in m.roles if r.id in SENIOR_ROLE_IDS]
            lines.append(f"• {m.mention} · {', '.join(roles)}")
        embed.description = "\n".join(lines)
    else:
        embed.description = "Сейчас список пуст."
    embed.set_footer(text=f"SEVEROV FAMILY • Участников: {len(members)}")
    async for message in channel.history(limit=30):
        if message.author == bot.user and message.embeds and message.embeds[0].title == "SEVEROV | Старший состав":
            try:
                await message.edit(embed=embed)
            except discord.HTTPException:
                pass
            return
    await channel.send(embed=embed)


class ApplicationModal(discord.ui.Modal, title="Заявка в семью Severov"):
    nickname = discord.ui.TextInput(label="Nick Name | Static ID", placeholder="Ваш Nick Name и Static ID", max_length=100)
    age = discord.ui.TextInput(label="Возраст IRL", placeholder="Сколько вам лет?", max_length=20)
    source = discord.ui.TextInput(label="Как узнали о семье?", placeholder="Расскажите, откуда узнали о Severov", max_length=300)
    families = discord.ui.TextInput(label="В каких семьях состояли?", placeholder="Укажите предыдущие семьи или напишите «Не состоял»", style=discord.TextStyle.paragraph, max_length=500)
    shooting = discord.ui.TextInput(label="Откат стрельбы (по желанию)", placeholder="Ссылка на откат или «Нет»", required=False, max_length=300)

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is None:
            return await interaction.response.send_message("Заявку можно подать только на сервере.", ephemeral=True)

        category = guild.get_channel(APPLICATION_CATEGORY_ID)
        if not isinstance(category, discord.CategoryChannel):
            return await interaction.response.send_message("Категория заявок не найдена. Сообщите администрации.", ephemeral=True)

        app_no = next_number("application")
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True),
        }
        for role_id in STAFF_ROLE_IDS:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True)

        safe_name = "".join(c.lower() if c.isalnum() else "-" for c in interaction.user.name)[:18].strip("-") or "user"
        channel = await guild.create_text_channel(
            name=f"заявка-{app_no:04d}-{safe_name}",
            category=category,
            overwrites=overwrites,
            topic=f"Заявка №{app_no} от {interaction.user} ({interaction.user.id})"
        )
        created = datetime.now(timezone.utc)
        with db() as con:
            con.execute("INSERT INTO applications(channel_id,app_no,user_id,created_at,status) VALUES(?,?,?,?,?)",
                        (channel.id, app_no, interaction.user.id, created.isoformat(), "open"))

        embed = base_embed(f"Заявка №{app_no:04d} | Severov", "Новая заявка на вступление в семью.")
        embed.add_field(name="Время подачи", value=discord.utils.format_dt(created, style="F"), inline=False)
        embed.add_field(name="Пользователь", value=f"{interaction.user.mention}\n`{interaction.user.id}`", inline=True)
        embed.add_field(name="Nick Name | Static ID", value=self.nickname.value, inline=False)
        embed.add_field(name="Возраст IRL", value=self.age.value, inline=True)
        embed.add_field(name="Как узнал о семье", value=self.source.value, inline=False)
        embed.add_field(name="Предыдущие семьи", value=self.families.value, inline=False)
        embed.add_field(name="Откат стрельбы", value=self.shooting.value or "Не указан", inline=False)

        role_mentions = " ".join(f"<@&{rid}>" for rid in STAFF_ROLE_IDS)
        await channel.send(role_mentions, embed=embed, view=ApplicationReviewView(app_no, interaction.user.id))
        await interaction.response.send_message(
            f"Заявка **№{app_no:04d}** отправлена. Создан отдельный канал: {channel.mention}.",
            ephemeral=True
        )


class RecruitmentView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Подать заявку в семью", style=discord.ButtonStyle.success, emoji="📩", custom_id="severov:apply")
    async def apply(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ApplicationModal())


class CallVoiceSelect(discord.ui.ChannelSelect):
    def __init__(self, app_no: int, user_id: int):
        super().__init__(placeholder="Выберите голосовой канал для обзвона",
                         channel_types=[discord.ChannelType.voice],
                         min_values=1, max_values=1)
        self.app_no = app_no
        self.user_id = user_id

    async def callback(self, interaction: discord.Interaction):
        if not staff_check(interaction):
            return await interaction.response.send_message("У вас нет доступа к заявкам.", ephemeral=True)
        channel = self.values[0]
        user = interaction.guild.get_member(self.user_id)
        if user is None:
            try:
                user = await interaction.guild.fetch_member(self.user_id)
            except discord.HTTPException:
                user = None
        if user:
            dm = base_embed("SEVEROV | Приглашение на обзвон",
                f"Ваша заявка **№{self.app_no:04d}** рассматривается.\n\n"
                f"Вас приглашают на голосовой обзвон в канал {channel.mention}.\n"
                "Подключитесь к указанному каналу, когда будете готовы.")
            sent = await safe_dm(user, dm)
            status = "Личное сообщение отправлено." if sent else "Не удалось отправить ЛС пользователю (возможно, закрыты личные сообщения)."
        else:
            status = "Пользователь уже не находится на сервере."
        await interaction.response.send_message(f"Канал выбран: {channel.mention}. {status}", ephemeral=True)


class CallVoiceView(discord.ui.View):
    def __init__(self, app_no: int, user_id: int):
        super().__init__(timeout=180)
        self.add_item(CallVoiceSelect(app_no, user_id))


class RejectModal(discord.ui.Modal, title="Отклонение заявки"):
    reason = discord.ui.TextInput(label="Причина отказа", placeholder="Обязательно укажите причину", style=discord.TextStyle.paragraph, min_length=3, max_length=700)

    def __init__(self, app_no: int, user_id: int):
        super().__init__()
        self.app_no = app_no
        self.user_id = user_id

    async def on_submit(self, interaction: discord.Interaction):
        if not staff_check(interaction):
            return await interaction.response.send_message("У вас нет доступа.", ephemeral=True)
        await finish_application(interaction, self.app_no, self.user_id, approved=False, reason=self.reason.value)


class ApplicationReviewView(discord.ui.View):
    def __init__(self, app_no: int, user_id: int):
        super().__init__(timeout=None)
        self.app_no = app_no
        self.user_id = user_id
        # У каждой заявки собственные persistent custom_id, чтобы кнопки разных каналов
        # не перехватывали друг друга после перезапуска бота.
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                action = "call" if child.label == "Пригласить на обзвон" else (
                    "approve" if child.label == "Одобрить заявку" else "reject"
                )
                child.custom_id = f"severov:{action}:{app_no}:{user_id}"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not staff_check(interaction):
            await interaction.response.send_message("Эти кнопки доступны только уполномоченным ролям.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Пригласить на обзвон", style=discord.ButtonStyle.primary, emoji="🎙️", custom_id="severov:call")
    async def call(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Выберите голосовой канал:", view=CallVoiceView(self.app_no, self.user_id), ephemeral=True)

    @discord.ui.button(label="Одобрить заявку", style=discord.ButtonStyle.success, emoji="✅", custom_id="severov:approve")
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        await finish_application(interaction, self.app_no, self.user_id, approved=True)

    @discord.ui.button(label="Отклонить заявку", style=discord.ButtonStyle.danger, emoji="❌", custom_id="severov:reject")
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RejectModal(self.app_no, self.user_id))


async def finish_application(interaction: discord.Interaction, app_no: int, user_id: int, approved: bool, reason: str = ""):
    guild = interaction.guild
    channel = interaction.channel
    if guild is None or not isinstance(channel, discord.TextChannel):
        return await interaction.response.send_message("Не удалось определить канал заявки.", ephemeral=True)

    with db() as con:
        row = con.execute("SELECT * FROM applications WHERE channel_id=? AND status='open'", (channel.id,)).fetchone()
        if not row:
            return await interaction.response.send_message("Эта заявка уже закрыта или не найдена.", ephemeral=True)
        con.execute("UPDATE applications SET status=? WHERE channel_id=?",
                    ("approved" if approved else "rejected", channel.id))

    applicant = guild.get_member(user_id)
    if applicant is None:
        try:
            applicant = await guild.fetch_member(user_id)
        except discord.HTTPException:
            applicant = None

    if approved and applicant:
        role = guild.get_role(MEMBER_ROLE_ID)
        if role:
            try:
                await applicant.add_roles(role, reason=f"Одобрена заявка Severov №{app_no:04d}")
            except discord.Forbidden:
                pass

    if applicant:
        if approved:
            dm = base_embed("SEVEROV | Заявка одобрена",
                f"Поздравляем! Ваша заявка **№{app_no:04d}** одобрена.\n"
                "Добро пожаловать в семью **Severov**. Вам выдана роль участника (если у бота есть необходимые права).")
        else:
            dm = base_embed("SEVEROV | Заявка отклонена",
                f"Ваша заявка **№{app_no:04d}** отклонена.\n\n**Причина:** {reason}")
        await safe_dm(applicant, dm)

    log_channel = await get_text_channel(guild, APPLICATION_LOG_CHANNEL_ID)
    if log_channel:
        log = base_embed(f"Заявка №{app_no:04d} | {'Одобрена' if approved else 'Отклонена'}")
        log.add_field(name="Пользователь", value=f"<@{user_id}>\n`{user_id}`", inline=True)
        log.add_field(name="Рассмотрел", value=interaction.user.mention, inline=True)
        log.add_field(name="Результат", value="Одобрена" if approved else "Отклонена", inline=True)
        if reason:
            log.add_field(name="Причина отказа", value=reason, inline=False)
        log.add_field(name="Дата", value=discord.utils.format_dt(datetime.now(timezone.utc), style="F"), inline=False)
        await log_channel.send(embed=log)

    await interaction.response.send_message(
        f"Заявка №{app_no:04d} {'одобрена' if approved else 'отклонена'}. Канал будет удалён.",
        ephemeral=True
    )
    await asyncio.sleep(2)
    try:
        await channel.delete(reason=f"Заявка Severov №{app_no:04d} закрыта")
    except discord.HTTPException:
        pass


class AFKReasonModal(discord.ui.Modal, title="Постановка в AFK"):
    reason = discord.ui.TextInput(label="Причина AFK", placeholder="Например: отошёл, дела, сон", max_length=200)

    async def on_submit(self, interaction: discord.Interaction):
        now = datetime.now(timezone.utc).isoformat()
        with db() as con:
            con.execute("INSERT OR REPLACE INTO afk(user_id,reason,since) VALUES(?,?,?)",
                        (interaction.user.id, self.reason.value, now))
        await interaction.response.send_message("Вы добавлены в AFK.", ephemeral=True)
        await update_afk_embed(interaction.guild)


class AFKView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Встать в AFK", style=discord.ButtonStyle.primary, emoji="🌙", custom_id="severov:afk_add")
    async def add_afk(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(AFKReasonModal())

    @discord.ui.button(label="Выйти с AFK", style=discord.ButtonStyle.success, emoji="↩️", custom_id="severov:afk_remove")
    async def remove_afk(self, interaction: discord.Interaction, button: discord.ui.Button):
        with db() as con:
            cur = con.execute("DELETE FROM afk WHERE user_id=?", (interaction.user.id,))
        if cur.rowcount:
            await interaction.response.send_message("Вы удалены из AFK.", ephemeral=True)
        else:
            await interaction.response.send_message("Вас нет в списке AFK.", ephemeral=True)
        await update_afk_embed(interaction.guild)


async def update_afk_embed(guild: discord.Guild | None):
    if guild is None:
        return
    channel = await get_text_channel(guild, AFK_CHANNEL_ID)
    if not channel:
        return
    with db() as con:
        rows = con.execute("SELECT * FROM afk ORDER BY since").fetchall()
    embed = base_embed("AFK | Список отсутствующих")
    if not rows:
        embed.description = "Сейчас никто не находится в AFK."
    else:
        lines = []
        for row in rows:
            member = guild.get_member(row["user_id"])
            name = member.mention if member else f"`{row['user_id']}`"
            try:
                dt = datetime.fromisoformat(row["since"])
                when = discord.utils.format_dt(dt, style="R")
            except ValueError:
                when = "время неизвестно"
            lines.append(f"• {name} — **{discord.utils.escape_markdown(row['reason'])}** ({when})")
        embed.description = "\n".join(lines)
    embed.set_footer(text=f"SEVEROV FAMILY • AFK: {len(rows)}")
    async for message in channel.history(limit=30):
        if message.author == bot.user and message.embeds and message.embeds[0].title == "AFK | Список отсутствующих":
            await message.edit(embed=embed, view=AFKView())
            return
    await channel.send(embed=embed, view=AFKView())


class MPModal(discord.ui.Modal, title="Создание мероприятия"):
    event_name = discord.ui.TextInput(label="Название мероприятия", placeholder="Например: Семейный сбор", max_length=100)
    event_time = discord.ui.TextInput(label="Время мероприятия", placeholder="Например: сегодня в 20:00 МСК", max_length=100)
    slots = discord.ui.TextInput(label="Количество мест", placeholder="Число участников", max_length=5)

    async def on_submit(self, interaction: discord.Interaction):
        if not mp_check(interaction):
            return await interaction.response.send_message("У вас нет прав на создание мероприятий.", ephemeral=True)
        try:
            slots = int(self.slots.value)
            if not 1 <= slots <= 500:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message("Количество мест должно быть числом от 1 до 500.", ephemeral=True)

        event_id = next_number("event")
        embed = base_embed(f"МЕРОПРИЯТИЕ | {self.event_name.value}",
            f"**Время:** {self.event_time.value}\n"
            f"**Свободных мест:** {slots}\n"
            f"**Организатор:** {interaction.user.mention}\n\n"
            "**Участники:** пока никто не записался.")
        embed.set_footer(text=f"SEVEROV FAMILY • Мероприятие №{event_id:04d}")
        view = MPEventView(event_id, slots, interaction.user.id)
        await interaction.response.send_message(f"<@&{MEMBER_ROLE_ID}>", embed=embed, view=view)
        try:
            await interaction.followup.send("Мероприятие опубликовано.", ephemeral=True)
        except discord.HTTPException:
            pass


class MPEventView(discord.ui.View):
    def __init__(self, event_id: int, slots: int, creator_id: int):
        # Панель мероприятия живёт сутки; её участники пока не восстанавливаются после рестарта.
        super().__init__(timeout=86400)
        self.event_id = event_id
        self.slots = slots
        self.creator_id = creator_id
        self.attendees: set[int] = set()
        self.finished = False

    @discord.ui.button(label="Присоединиться", style=discord.ButtonStyle.success, emoji="➕")
    async def join(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            return await interaction.response.send_message("Запись на мероприятие завершена.", ephemeral=True)
        if interaction.user.id in self.attendees:
            self.attendees.remove(interaction.user.id)
            msg = "Вы удалены из списка участников."
        elif len(self.attendees) >= self.slots:
            return await interaction.response.send_message("Свободных мест больше нет.", ephemeral=True)
        else:
            self.attendees.add(interaction.user.id)
            msg = "Вы добавлены в список участников."
        await self.refresh(interaction)
        await interaction.response.send_message(msg, ephemeral=True)

    @discord.ui.button(label="Завершить сбор", style=discord.ButtonStyle.danger, emoji="🔒")
    async def finish(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not mp_check(interaction):
            return await interaction.response.send_message("Завершить сбор могут только организаторы с разрешёнными ролями.", ephemeral=True)
        self.finished = True
        for child in self.children:
            child.disabled = True
        await self.refresh(interaction)
        await interaction.response.send_message("Сбор участников завершён.", ephemeral=True)

    async def refresh(self, interaction: discord.Interaction):
        embed = interaction.message.embeds[0].copy()
        names = [f"<@{uid}>" for uid in sorted(self.attendees)]
        embed.description = "\n".join([
            f"**Время:** {embed.description.split('**Время:** ')[1].splitlines()[0]}",
            f"**Свободных мест:** {max(0, self.slots-len(self.attendees))} из {self.slots}",
            f"**Организатор:** <@{self.creator_id}>",
            "",
            "**Участники:**",
            "\n".join(names) if names else "Пока никто не записался."
        ])
        await interaction.message.edit(embed=embed, view=self)


@bot.event
async def on_ready():
    init_db()
    bot.add_view(RecruitmentView())
    bot.add_view(AFKView())
    # Persistent review buttons need per-application instances reconstructed from DB.
    for guild in bot.guilds:
        with db() as con:
            rows = con.execute("SELECT * FROM applications WHERE status='open'").fetchall()
        for row in rows:
            bot.add_view(ApplicationReviewView(row["app_no"], row["user_id"]))
        await ensure_static_embeds(guild)
        await update_afk_embed(guild)
    try:
        if GUILD_ID:
            guild_obj = discord.Object(id=GUILD_ID)
            bot.tree.copy_global_to(guild=guild_obj)
            await bot.tree.sync(guild=guild_obj)
        else:
            await bot.tree.sync()
    except Exception as exc:
        print(f"Slash command sync error: {exc}")
    print(f"Severov bot online as {bot.user}")


@bot.event
async def on_member_join(member: discord.Member):
    channel = await get_text_channel(member.guild, WELCOME_CHANNEL_ID)
    if channel:
        embed = base_embed(random.choice(WELCOME_MESSAGES))
        embed.description = f"{member.mention}, добро пожаловать в семью **Severov**!"
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="Участник", value=f"{member.mention}\n`{member}`", inline=True)
        embed.add_field(name="Участников на сервере", value=str(member.guild.member_count), inline=True)
        await channel.send(embed=embed)
    await refresh_senior_panel(member.guild)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    before_roles = {r.id for r in before.roles}
    after_roles = {r.id for r in after.roles}
    if (before_roles ^ after_roles) & SENIOR_ROLE_IDS:
        await refresh_senior_panel(after.guild)


@bot.event
async def on_member_remove(member: discord.Member):
    await refresh_senior_panel(member.guild)


@bot.event
async def on_guild_join(guild: discord.Guild):
    channel = await get_text_channel(guild, RECRUITMENT_CHANNEL_ID)
    if channel:
        embed = base_embed("SEVEROV | Открыт набор в семью",
            "Семья **Severov** открывает набор новых участников.\n\n"
            "Ищем активных, адекватных и готовых играть в команде людей. "
            "Заполни короткую анкету, и старший состав рассмотрит твою заявку.\n\n"
            "**Перед подачей:** отвечай честно и указывай актуальные данные.\n"
            "После отправки заявки для тебя будет создан отдельный приватный канал.")
        embed.add_field(name="Набор", value="🟢 Открыт", inline=True)
        embed.add_field(name="Рассмотрение", value="Старшим составом", inline=True)
        embed.set_thumbnail(url=guild.icon.url if guild.icon else discord.Embed.Empty)
        await channel.send(embed=embed, view=RecruitmentView())
    await ensure_static_embeds(guild)


@bot.tree.command(name="мп", description="Создать мероприятие семьи Severov")
async def mp(interaction: discord.Interaction):
    if not mp_check(interaction):
        return await interaction.response.send_message("Команда доступна только участникам старшего состава с разрешёнными ролями.", ephemeral=True)
    await interaction.response.send_modal(MPModal())


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if interaction.response.is_done():
        await interaction.followup.send("Произошла ошибка при выполнении команды.", ephemeral=True)
    else:
        await interaction.response.send_message("Произошла ошибка при выполнении команды.", ephemeral=True)
    print(f"App command error: {error!r}")


if not TOKEN:
    raise RuntimeError("В .env не задан DISCORD_TOKEN")

bot.run(TOKEN)
