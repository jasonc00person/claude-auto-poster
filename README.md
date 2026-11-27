# Claude Auto Poster

Say **"post this video"** and Claude writes the caption and posts it to Instagram, TikTok, YouTube Shorts, LinkedIn, Facebook and Threads. All at once. No apps to open, no settings to touch, no code.

## What it does

> **You:** post the newest video in my Downloads
>
> **Claude:** listens to the video, writes a caption from what you actually said, shows it to you, and posts it everywhere when you say yes. Then it sends you the links.

It can also schedule posts ("post this Friday at 9am"), put a photo or clip on your Instagram Story, and tell you whether a post went out.

## What you need

1. **Claude Code**, Claude's app for your computer ([get it here](https://claude.com/claude-code)). It needs a paid Claude plan.
2. **A free Zernio account.** Zernio is the service that does the actual posting. Your first 2 connected accounts are free, no card needed.

That's it. Claude installs everything else for you.

## Setup (about 5 minutes)

**1. Get this folder onto your computer.** Open Claude Code and paste this in:

```
Clone https://github.com/jasonc00person/claude-auto-poster into my home folder, then follow the setup in its CLAUDE.md
```

Or click the green **Code** button at the top of this page, then **Download ZIP**. Unzip it, open the folder in Claude Code, and type "set me up".

**2. Follow along.** Claude installs everything by itself. It only asks you for the two things nobody else can do:

- Sign up for Zernio and connect your social accounts (you log in to each one and click Allow).
- Copy your Zernio key (one click) and tell Claude "copied".

**3. Done.** Claude tells you which accounts it will post to.

## How to use it

Open the `claude-auto-poster` folder in Claude Code and say what you want, in your own words:

- "post the newest video in my Downloads"
- "post the video on my Desktop called reel.mp4, Instagram and TikTok only"
- "post this with the caption: three tools I use every day"
- "schedule it for Friday at 9am"
- "put this photo on my Instagram story"
- "did my post go out?"

## How it works (the no-code version)

Think of it like mailing a package:

1. **Claude is your assistant.** It finds your video, listens to it, and writes the caption from what you said.
2. **Zernio is the mail carrier.** When you connected your accounts, you gave Zernio permission to post for you. Claude hands it the video and the caption.
3. **Zernio delivers it** to every account you connected, and Claude tells you where it landed.

The listening (turning your speech into text) happens on your own computer with a free tool. Your video only leaves your computer when it's uploaded to be posted.

**It stops the usual mistakes before they happen:**

- Never posts the same video twice, even if your internet drops in the middle of a post.
- Only puts a video on YouTube as a Short (vertical, 3 minutes or less), so a horizontal clip never lands on your channel as a regular video by accident.
- Catches files that are too big for Instagram (4K files make Instagram hang forever) and shrinks them first.
- Keeps your Threads caption under Threads' 500-character limit.
- Won't schedule a post for a time that already passed.
- Shows you the caption before anything goes live.

## Is it safe?

- **Your passwords:** never seen by Claude or by this tool. You log in to each app on its own official page.
- **Your Zernio key:** saved in a private file on your computer. It never shows up in the chat and never gets uploaded to GitHub.
- **Your computer:** nothing is installed system-wide and nothing asks for your password. The tools Claude sets up live in one folder (`~/.cache/auto-poster`). Delete it and they're gone.

## What it costs

- **This tool:** free.
- **Zernio:** your first 2 connected accounts are free. More cost a few dollars per account per month ([current pricing](https://zernio.com/pricing)).
- **Speech to text:** free, it runs on your computer.

## If something goes wrong

Tell Claude what happened in plain English ("TikTok failed", "it says my accounts don't belong to me"). It knows the fixes. The common ones:

- **"accounts do not belong to this user":** say "refresh my accounts".
- **TikTok says it's "at capacity":** TikTok's daily limit for Zernio got hit. Try again in a few hours, or say "send it to TikTok as a draft" and finish it from the TikTok app's inbox.
- **Instagram won't connect:** it has to be a Professional account. That's a free switch in the Instagram app: Settings, then Account type and tools.
- **Facebook:** posts go to a Facebook Page, not a personal profile.
- **Remove it all:** delete this folder and `~/.cache/auto-poster`.

Built for Mac, Windows and Linux.

## What's in this folder

For the curious. You never need to open any of these.

- `CLAUDE.md`: Claude's instructions for setting you up and talking to you.
- `.claude/skills/auto-poster/SKILL.md`: how Claude posts, writes captions, and handles every edge case.
- `.claude/skills/auto-poster/scripts/`: the scripts that do the work. `setup.sh` installs, `autopost` posts, `transcribe_for_caption.sh` listens to the video.
- `.claude/skills/auto-poster/tests/`: 35 automatic tests that run the posting script against a fake Zernio.

---

Made by **Jason Cooperson**. This is the same poster I use for my own short-form videos.

Want the whole system behind it, from research and scripts to editing and posting, all run by Claude? That's what we build in **AI Leverage Lab**: [skool.com/leveragelab](https://www.skool.com/leveragelab)

[YouTube](https://www.youtube.com/@jasoncooperson) · [Instagram](https://www.instagram.com/jasoncooperson/) · [TikTok](https://www.tiktok.com/@jasoncooperson)
