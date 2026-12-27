# Reviewer Maker

A Windows app that turns lecture files into cards you can drill. It reads PDFs, scans, photos, Word and PowerPoint files, writes the cards with an AI that runs on your own computer, and checks every card against your notes. Anything it isn't sure about gets a flag and stays out of Study until you look at it.

## Install
1. Download `ReviewerMakerSetup-….exe` from [the newest release](https://github.com/jepoydeez/reviewer-maker/releases/latest) and open it.
2. Windows may show "Windows protected your PC", because the app isn't signed with a paid certificate. Press **More info**, then **Run anyway**. Do this only for a file from this page.
3. The app shows how to set up an AI. With an NVIDIA card of 8 GB or more, the free local AI is the best choice.

It needs 64-bit Windows 10 or 11. It installs for your account only and doesn't ask for an administrator.

## Updates
Once a day the app looks for:
- a new version of itself. Press **Update**: it downloads the file, checks that it is the published one, saves a copy of your data, and opens again by itself.
- a newer version of your AI model. The app tries the old and the new one on sample pages, and puts the old one back if the new one does worse.
- a better model for your graphics card. It is tested next to the one you use, and you choose.
- AI keys that stopped working.

The check fetches public files from GitHub and Ollama and sends nothing about you or your decks. Nothing is installed until you press a button. You can turn it off in Settings.

## Choosing an AI
- **Local AI**: free and private. Needs Ollama, which the app helps you install.
- **Gemini**: your own Google key, with a free daily limit.
- **OpenAI** and **Claude**: your own API key. You are billed for each request. A ChatGPT or Claude subscription doesn't include it.
- **Copy and paste**: the app writes the prompts, and you paste them into any AI.

Keys are kept in Windows Credential Manager. A cloud AI is used only after you allow it, and never for a deck marked **Keep this deck on this computer**.

## Use it
1. **New deck**, then add your slides.
2. To use a book, press **Add a book and pick its pages**. The app reads its contents and suggests the sections that match your coverage list.
3. If a file has equations the app can't read reliably, press **Read equations with AI**.
4. Check flagged pages in **Flags**. No cards are made from the parts in question until you do.
5. **Make cards**: choose question types, how many, and which AI.
6. Resolve flagged cards: **Confirm**, **Edit** or **Delete**. Flagged cards never appear in Study.
7. **Study**: a quiz, flip cards, or time pressure, where every card has its own countdown.

### Set aside
Cards that an exam wouldn't ask, such as a number from one worked example, one value out of a table of data, or the exact wording of a slide. They stay out of Study until you put them back.

### What gets flagged
- Pages: weak scans, pages where two readings disagree, and single equations that aren't certain.
- Cards whose quote, number, sign or equation isn't in your notes, whose other choices may also be right, that contradict the notes or themselves, that mix up rows of a table, or that got another answer in a second, blind check.

**A card without a flag can still be wrong.** The checks are best at equations and numbers. A sentence that is wrong only in its meaning depends on the second AI check, and no check can tell when the slide itself has a mistake. Look over new cards before you rely on them.

## Publish to your own server (optional)
The **Online** page connects the app to a server of your own, which the mobile app uses. The server is a separate project. `rm/static/marking` is a copy of the files that server marks typed answers with, so that the preview shows what ranked rounds will do. Copy them again when they change there.

The **Feedback** page (`rm/feedback.py`) shows what players wrote and the problems their phones reported. It is only ever shown as text. The same module works out the meter of the server's free limit on the Online page.
- The app makes a secret, which you paste into the server once. It is kept in Windows Credential Manager.
- **Publish or share** asks what a deck is for. A ranked deck keeps its answers on the server. A deck shared for Study can be added by anyone with its link, answers included. A deck is never both.
- It first shows everything that will be sent: the deck's name and subject, and each ready card with the name of its source and page. Flagged and set-aside cards, files, page pictures and quoted passages are never sent. A deck marked **Keep this deck on this computer** can't be published.
- You can reset a player's PIN, remove a player, and keep a copy of everyone's progress in a folder.

## Your data
Everything is in `%LOCALAPPDATA%\ReviewerMaker`, with copies from before each update in its `backups` folder. Removing the app keeps that folder. Delete it to remove your decks. Your original files are never changed.

If something goes wrong, **Settings, Export report for troubleshooting** saves a zip in Downloads. It holds your decks, note text and error logs, and never your AI keys. Nothing is sent anywhere.

## For developers
`py -m pip install -r requirements.txt`, then `py app.py`. A tag such as `v2.0.0` builds, tests and publishes the installer (`.github/workflows/build.yml`). `rm/models.json` is the list of models that installed copies read once a day.

KaTeX (MIT licence) is included for formulas. The licences of the other parts are in `THIRD_PARTY_LICENSES.txt`, inside the installed app's `_internal` folder.
