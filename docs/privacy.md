# Privacy policy

*Personal Assistant 101. Last updated December 19, 2026.*

Personal Assistant 101 is a personal project. I build it for myself and I'm its only user; it isn't offered to anyone else.

## What Google data it uses, and why

- **Google Calendar:** reads my events to answer questions like "what's on Friday?", and adds, changes or deletes an event only when I approve that one change with a tap. It never changes my calendar on its own.
- **Google Tasks:** reads my to-do lists to answer questions about them, and adds, changes or marks a to-do done only when I approve that one change with a tap. It never deletes a to-do.
- **Gmail:** reads my email, read-only, to answer questions about it and, from the email I sent, to learn how I write and to find what I said I'd do. It can't send or delete email, and it doesn't save drafts in Gmail: when I ask for one, it writes the draft in the app, and I open it in my mail app and send it myself.
- **Google Drive (only once I turn it on):** searches my work account's Drive and reads Google Docs, Sheets, Slides, PDFs and plain text files, read-only, to answer questions about them. It never changes, moves, shares or deletes a file, and it doesn't keep a copy: the text of a file, or a whole PDF, is sent to Claude only for the request that asked about it.

- **How it reaches Google:** through Google's own APIs, or, once I turn it on, through Google's own MCP servers for Calendar, Tasks, Gmail and Drive. Either way the data goes only between Google and the app. For the MCP servers it asks for the permission to see and edit my calendar events (`calendar.events`), since they don't accept the narrower "events on calendars I own"; it still only changes an event after my tap.

## How it's handled

- It's used only to answer my own requests and to suggest changes I approve. It isn't sold, used for ads, or shared with anyone.
- The app's data lives in its own private database. The parts of my Google data a request needs are sent to Anthropic's Claude API to answer it, and nowhere else, except that the answer to a spoken request can come back as a notification on my own phone. That notification goes through the push service of my phone's browser (Apple's, on an iPhone), encrypted so only my phone can read it. Anthropic's terms don't allow it to train models on that data. When web search is turned on, Claude can look things up on the web through Anthropic's own search tool; it's told to search only for public facts and never to put my Google data in a search, and every search it makes is logged for me to see. When reading pages is turned on, it can open only a link I gave it myself, through Anthropic's own web fetch tool.
- Server logs hold no content. The app's own log of what I asked and what it did, and its notes on what happened to changes I approved, are deleted after 7 days. My last few requests and its answers are kept for about 10 minutes after the last one, so a follow-up question makes sense.
- I can delete what it saves, and remove its access to my Google account at any time at [myaccount.google.com/permissions](https://myaccount.google.com/permissions).

## Google API Services User Data Policy

Personal Assistant 101's use and transfer of information received from Google APIs adheres to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy), including the Limited Use requirements.

## Contact

Open an issue on the [GitHub repo](https://github.com/RW290/Personal-Assistant/issues).
