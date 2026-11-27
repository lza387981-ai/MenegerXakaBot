# MenegerXakaBot

Telegram group moderation bot. Only the owner Telegram ID `8456114247` can run moderation commands.

## Deploy on Railway

1. Create a Railway project and deploy this GitHub repository.
2. Add Variables:
   - `BOT_TOKEN` = your token from @BotFather
   - `OWNER_ID` = `8456114247`
3. Railway installs packages from `requirements.txt` and uses the `Procfile` worker command.
4. Deploy and check the deployment logs.

Never commit your real bot token. Use Railway Variables, not GitHub files.

## Setup in Telegram

Add the bot to your group and promote it to administrator. Give it the permissions needed for restricting members, banning users, and deleting messages.

## Commands

Commands are restricted to the owner ID above:
- `/mute 1min` — reply to a member's message. Durations: `30s`, `1min`, `1h`, `1d`, `1w`.
- `/unmute` — reply to a member's message.
- `/ban` — reply to a member's message.
- `/unban 123456789` — unban by numeric Telegram user ID.
- `/kick` — reply to a member's message.
- `/warn` and `/warnings` — reply to a member's message.
- `/clear` — deletes the command and, if replied to, that one message.

Telegram bots cannot retrieve arbitrary old chat history, so `/clear` cannot clear the last N messages with this implementation. Replying to a member's message is the reliable way to select a target.
