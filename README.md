# Hey Vicky

Meet Vicky, a companion who lives on your desktop. She walks around your screen, talks with you out loud, remembers what matters
to you, and helps with small jobs such as reminders, notes and finding files.

![Vicky walks across the screen, says hello and runs off](docs/images/vicky.gif)

Her voice, her ears and her memory run on your own computer. Only her thinking uses an AI model on the internet, and
you choose which one.

## What she can do

- **Talk.** Type to her, or let her hear you and answer aloud in English or Spanish. A second, quicker set of voices
  also speaks Japanese.
- **Remember.** She keeps facts and short summaries of your conversations. You can see them and delete them.
- **Help.** Reminders, notes, weather, web search, reading web pages, finding and opening your files, and starting
  apps and music. She asks for your yes before she deletes anything.
- **Move like a person.** She walks, sits, climbs the edges of your screen, and has a backpack full of gadgets. All of
  it is drawn and animated in code, without image files.
- **Speak up on her own**, now and then, when she has something worth saying. You can turn this off.

![Vicky in her four colour sets](docs/images/vicky-looks.png)

## Get started

You need one free API key for an AI model. An API key is a password that lets a program use an online service. Vicky asks
for it when she starts and shows you where to get one: [Google Gemini](https://aistudio.google.com/apikey) and
[Groq](https://console.groq.com/keys) both have a free plan.

### Windows

1. Download **HeyVicky-Setup.exe** from the [newest release](https://github.com/arcaenux/hey-vicky/releases/latest).
2. Open it. Windows may say that it protected your PC, because the app doesn't have a paid signature yet. If you trust
   this project, choose **More info**, then **Run anyway**.
3. Start **Hey Vicky** from the Start menu, and tell her your name and your key.

### Linux, or from the code

1. **Install [uv](https://docs.astral.sh/uv/getting-started/installation/).** It installs the right Python version and
   everything else Vicky needs.
2. **Get the code:**

   ```sh
   git clone https://github.com/arcaenux/hey-vicky.git
   cd hey-vicky
   ```

3. **Start her**, and tell her your name and your key. On Windows you can also double-click `start_vicky.bat`.

   ```sh
   uv run python -m vicky.body
   ```

The first start downloads her voice, about 120 MB. With a key for both services, she switches to the other one when the
first is busy.

**On Linux** you also need PortAudio for sound: `sudo apt install libportaudio2` on Debian and Ubuntu. She needs X11 or
XWayland, because Wayland doesn't let a program place its own window. Climbing on your windows and the talk keys are for
Windows only.

## Using her

| To do this | Do that |
| --- | --- |
| Talk to her | Click her and type |
| Move her | Drag her, and let go |
| Let her hear you | Right-click, **Let her hear me** (a download of about 660 MB; it uses about 1.2 GB of memory) |
| Talk without clicking (Windows) | Press Ctrl+Alt+V |
| See what she remembers | Right-click, **What do you remember?** |
| Delete a memory | Type "forget that", `/forget 12` or `/forget all` |
| Change your name or key | Right-click, **Name and key…** |
| Change her voice or colours | Right-click, **Voice** or **Colours** |

If you only want to chat in a terminal: `uv run python -m vicky.chat`

Her personality is in [character.md](character.md). Edit it, and she changes with your next message. All other options
are explained in [.env.example](.env.example), and yours are in the file `.env`.

In the Windows app, right-click her and choose **Open the folder with her data** to find `.env`. To change her
personality there, put your own `character.md` in that folder and start her again.

## Your privacy

| What | Where it goes |
| --- | --- |
| Your conversations and her memories | Saved in `data/vicky.db` on your computer. The file isn't encrypted |
| Your key | Saved in `.env` on your computer, not encrypted. It's only sent to the service it belongs to |
| Your messages | The AI service you chose, with the recent conversation, a few memories, and the date and time |
| Your microphone | Off until you turn it on. Sound is turned into text on your computer and never sent |
| Your screen | She never looks at it. If you let her climb on windows, she only learns where they are |
| Your files | She can find them by name and open them for you. File names in a result go to the AI service, the contents don't |
| Weather and search | What she looks up goes to Open-Meteo, Wikipedia or Tavily |

Free AI plans may use what you send to improve their models, so read the terms of the service you choose.

## How it works

```
vicky/
├── body/       her window: drawing, movement, speech bubble, menu
├── voice/      speaking and listening, both on your computer
├── memory/     the database: conversations, facts, summaries
├── tools/      what she can do: reminders, files, web
├── scheduler/  when reminders ring and when she speaks up
├── core.py     every message goes through here
├── brain.py    the only file that talks to AI models
└── persona.py  turns character.md into her instructions
```

Any service that accepts OpenAI-style requests can be her brain. [docs/providers.md](docs/providers.md) explains how to
add one, including a model on your own computer.

## Taking part

Bug reports and ideas are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) has the details. This is a personal project, so
replies and updates come when there's time.

## Licence

Copyright © 2026 arcaenux. [GPL-3.0](LICENSE): you may use, change and share Vicky. If you share a changed version, share its code under the same
licence. [THIRD_PARTY.md](THIRD_PARTY.md) lists the libraries and models she uses, which have licences of their own.
