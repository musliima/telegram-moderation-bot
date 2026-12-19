# AI-Powered Anonymous Telegram Bot

A Telegram bot designed for an anonymous channel, allowing users to submit messages anonymously.

## How It Works

### 1. Anonymous Submission

Users submit messages directly through the bot.

<img src="screenshots/user_submission.jpg" width="400">

### 2. AI-Powered Moderation

All text submissions are automatically screened by AI and sent to the administrator for review. Potentially inappropriate content is flagged and hidden using Telegram's spoiler formatting.

<img src="screenshots/ai_moderation.jpg" width="400">

### 3. Manual Approval

The administrator can publish submissions directly to the dedicated channel or reject them by clicking the **Publish** or **Reject** buttons.

<img src="screenshots/admin_view.jpg" width="400">

### 4. Channel Publication

Approved submissions are automatically numbered and published to the channel.

<img src="screenshots/publication.jpg" width="400">

## Features

- **Anonymous submissions**
- **AI-powered content moderation**
- **Automatic spoiler formatting**
- **Manual approval and rejection**
- **Automatic publication numbering**
- **Custom counter** - adjustable using `/setcounter`
- **Anti-spam protection**
- **Secure webhook authentication**

## Tech Stack

`Python` · `aiogram` · `FastAPI` · `OpenAI` · `Render`