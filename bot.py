
import os
import sqlite3
import calendar
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ConversationHandler, ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
TZ = ZoneInfo("Asia/Yerevan")
DB = "payments.db"

NAME, AMOUNT, DATE, FREQUENCY, REMINDERS = range(5)


def connect():
    return sqlite3.connect(DB)


def init_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                amount REAL NOT NULL,
                due_date TEXT NOT NULL,
                frequency TEXT NOT NULL,
                reminders TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS sent (
                payment_id INTEGER,
                due_date TEXT,
                reminder_day INTEGER,
                PRIMARY KEY(payment_id, due_date, reminder_day)
            )
        """)


def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Ավելացնել վճարում", callback_data="add")],
        [InlineKeyboardButton("📋 Իմ վճարումները", callback_data="list")],
        [InlineKeyboardButton("ℹ️ Օգնություն", callback_data="help")]
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Բարև՛ 👋\n\n"
        "Ես՝ «Իմ Օգնականը», քո անձնական հիշեցումների բոտն եմ։\n\n"
        "Ավելացրու վճարումներդ, ընտրիր հիշեցումների օրերը "
        "և ես քեզ կհիշեցնեմ։",
        reply_markup=menu()
    )


async def start_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer()
        await query.message.reply_text("Գրիր վճարման անվանումը։")
    else:
        await update.message.reply_text("Գրիր վճարման անվանումը։")
    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("Գրիր վճարման գումարը՝ դրամով։")
    return AMOUNT


async def get_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = float(update.message.text.replace(",", "."))
        if amount <= 0:
            raise ValueError
        context.user_data["amount"] = amount
    except ValueError:
        await update.message.reply_text("Խնդրում եմ գրիր ճիշտ գումար։")
        return AMOUNT

    await update.message.reply_text(
        "Գրիր վճարման օրը այս ձևով՝ ՏՏՏՏ-ԱԱ-ՕՕ\n"
        "Օրինակ՝ 2027-01-15"
    )
    return DATE


async def get_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        due = date.fromisoformat(update.message.text.strip())
        if due < date.today():
            raise ValueError
        context.user_data["due"] = due.isoformat()
    except ValueError:
        await update.message.reply_text(
            "Ամսաթիվը սխալ է։ Օրինակ՝ 2027-01-15"
        )
        return DATE

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("Մեկ անգամ", callback_data="once")],
        [InlineKeyboardButton("Ամեն շաբաթ", callback_data="weekly")],
        [InlineKeyboardButton("Ամեն ամիս", callback_data="monthly")],
        [InlineKeyboardButton("Ամեն տարի", callback_data="yearly")]
    ])
    await update.message.reply_text(
        "Ընտրիր վճարման կրկնության հաճախականությունը։",
        reply_markup=keyboard
    )
    return FREQUENCY


async def get_frequency(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["frequency"] = query.data

    await query.message.reply_text(
        "Քանի՞ օր առաջ հիշեցնեմ։\n\n"
        "Գրիր օրերի քանակները՝ ստորակետով բաժանած։\n"
        "Օրինակ՝ 7,3,1,0\n\n"
        "0 նշանակում է հենց վճարման օրը։"
    )
    return REMINDERS


async def get_reminders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        days = sorted(set(
            int(x.strip()) for x in update.message.text.split(",")
        ), reverse=True)
        if not days or any(x < 0 or x > 30 for x in days):
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            "Գրիր ճիշտ օրեր, օրինակ՝ 7,3,1,0։"
        )
        return REMINDERS

    data = context.user_data
    with connect() as db:
        db.execute("""
            INSERT INTO payments
            (user_id, name, amount, due_date, frequency, reminders)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            update.effective_user.id,
            data["name"],
            data["amount"],
            data["due"],
            data["frequency"],
            ",".join(map(str, days))
        ))

    context.user_data.clear()
    await update.message.reply_text(
        "✅ Վճարումը հաջողությամբ ավելացվեց։",
        reply_markup=menu()
    )
    return ConversationHandler.END


def next_date(due, frequency):
    if frequency == "weekly":
        return due + timedelta(days=7)

    if frequency == "monthly":
        month = due.month + 1
        year = due.year
        if month > 12:
            month = 1
            year += 1
        day = min(due.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)

    if frequency == "yearly":
        year = due.year + 1
        day = min(due.day, calendar.monthrange(year, due.month)[1])
        return date(year, due.month, day)

    return None


async def show_payments(update, context):
    query = update.callback_query
    await query.answer()

    with connect() as db:
        rows = db.execute(
            "SELECT * FROM payments WHERE user_id=? ORDER BY due_date",
            (query.from_user.id,)
        ).fetchall()

    if not rows:
        await query.message.reply_text("Դեռ վճարումներ չունես։")
        return

    for row in rows:
        pid, uid, name, amount, due, freq, reminders = row

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Վճարել եմ", callback_data=f"paid:{pid}"),
                InlineKeyboardButton("🗑 Ջնջել", callback_data=f"delete:{pid}")
            ]
        ])

        await query.message.reply_text(
            f"📌 {name}\n"
            f"💰 {amount:,.0f} դրամ\n"
            f"📅 Վճարման օրը՝ {due}",
            reply_markup=keyboard
        )


async def payment_action(update, context):
    query = update.callback_query
    await query.answer()

    action, pid = query.data.split(":")
    pid = int(pid)
    uid = query.from_user.id

    with connect() as db:
        row = db.execute(
            "SELECT due_date, frequency FROM payments "
            "WHERE id=? AND user_id=?",
            (pid, uid)
        ).fetchone()

        if not row:
            await query.message.reply_text("Վճարումը չի գտնվել։")
            return

        if action == "delete":
            db.execute(
                "DELETE FROM payments WHERE id=? AND user_id=?",
                (pid, uid)
            )
            db.execute("DELETE FROM sent WHERE payment_id=?", (pid,))
            await query.message.reply_text("🗑 Վճարումը ջնջվեց։")

        elif action == "paid":
            due = date.fromisoformat(row[0])
            frequency = row[1]
            following = next_date(due, frequency)

            if following:
                db.execute(
                    "UPDATE payments SET due_date=? WHERE id=?",
                    (following.isoformat(), pid)
                )
                db.execute("DELETE FROM sent WHERE payment_id=?", (pid,))
                await query.message.reply_text(
                    f"✅ Նշվեց որպես վճարված։\n"
                    f"Հաջորդ վճարումը՝ {following}"
                )
            else:
                db.execute(
                    "DELETE FROM payments WHERE id=? AND user_id=?",
                    (pid, uid)
                )
                db.execute("DELETE FROM sent WHERE payment_id=?", (pid,))
                await query.message.reply_text(
                    "✅ Վճարումը նշվեց որպես կատարված։"
                )


async def reminders_job(context: ContextTypes.DEFAULT_TYPE):
    today = datetime.now(TZ).date()

    with connect() as db:
        rows = db.execute("SELECT * FROM payments").fetchall()

        for row in rows:
            pid, uid, name, amount, due, freq, reminders = row
            due_date = date.fromisoformat(due)

            for days in map(int, reminders.split(",")):
                if due_date - timedelta(days=days) != today:
                    continue

                already_sent = db.execute(
                    "SELECT 1 FROM sent WHERE payment_id=? "
                    "AND due_date=? AND reminder_day=?",
                    (pid, due, days)
                ).fetchone()

                if already_sent:
                    continue

                message = (
                    f"🔔 Հիշեցում\n\n"
                    f"Վճարում՝ {name}\n"
                    f"Գումար՝ {amount:,.0f} դրամ\n"
                    f"Վճարման օրը՝ {due}"
                )

                try:
                    await context.bot.send_message(uid, message)
                    db.execute(
                        "INSERT INTO sent VALUES (?, ?, ?)",
                        (pid, due, days)
                    )
                except Exception as error:
                    print("Reminder error:", error)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Օգտագործիր ընտրացանկը՝ վճարումներ ավելացնելու "
        "և դրանք կառավարելու համար։"
    )


async def button_handler(update, context):
    query = update.callback_query

    if query.data == "list":
        await show_payments(update, context)

    elif query.data == "help":
        await query.answer()
        await query.message.reply_text(
            "Ավելացրու վճարում, ընտրիր ամսաթիվն ու հիշեցման օրերը։"
        )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN-ը կարգավորված չէ։")

    init_db()

    app = Application.builder().token(TOKEN).build()

    conversation = ConversationHandler(
        entry_points=[
            CommandHandler("add", start_add),
            CallbackQueryHandler(start_add, pattern="^add$")
        ],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_amount)],
            DATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_date)],
            FREQUENCY: [CallbackQueryHandler(get_frequency, pattern="^(once|weekly|monthly|yearly)$")],
            REMINDERS: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_reminders)]
        },
        fallbacks=[CommandHandler("start", start)]
    )

    app.add_handler(conversation)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(button_handler, pattern="^(list|help)$"))
    app.add_handler(CallbackQueryHandler(payment_action, pattern="^(paid|delete):"))

    app.job_queue.run_repeating(
        reminders_job, interval=3600, first=10
    )

    print("Im Ognakan bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
