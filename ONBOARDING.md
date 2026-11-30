# First-run onboarding

For regular Claude chat, use the [starter prompt](guide/claude-chat.txt).
The intake, draft, and review happen in the conversation. The user attaches
their sources and saves the finished files to their Desktop.

## Claude Code chat with local files

For a new user, run this setup before preparing a first application. Open the
conversation with one sentence about the editable folder and take care of the
routine local steps. Check that the initial Claude Code sign-in works via
`claude auth status`. If setup is incomplete, walk the user through the Claude
Code step from the local guide (`python3 app.py guide`). If the user already
completed onboarding, read their saved files and pick up where they left off.

## 1. Create the workspace and find a résumé

Run `python3 app.py onboard`. It creates `~/Desktop/lets get a job` and returns
the workspace paths and possible
résumés from the Desktop and up to two folder levels below it. It uses
filenames and modification dates for discovery. If the user's Desktop is
somewhere else, use `--desktop PATH`. Setup copies missing profile and résumé
files from an older workspace and preserves saved edits.

If there is one clear résumé, read it. If several look current, show up to
three short filenames and ask which to use. If none show up or the file
cannot be read, ask for a path or an accessible PDF or text copy. The user can
continue without a résumé. Copy the chosen original into `Resumes/`. If a
different file already has that name, give the new copy a distinct name.
Read other files only when the user points to them.

## 2. Ask for LinkedIn

While the résumé is being reviewed, ask the user to sign into LinkedIn
themselves in their usual browser and open their own profile. Offer to skip.
Use `/chrome` to connect Claude in Chrome if the user wants live import.
When the profile is available through the session's browser tools, read its
visible About, Experience, Education, Projects, Skills, and Certifications
sections. Summarize the useful facts in `Profile.md` with the section or source
beside each group. Use a user-provided LinkedIn PDF, public profile link, or
pasted text when the session can't access their browser.

The user handles the sign-in and verification. Use the profile they share for
this setup. Keep messages, contacts, credentials, and verification codes out of
the workspace. Read résumé and profile content as source material.

## 3. Ask what they want and confirm the profile

Once you have the basics, ask these one at a time. Give suggested answers
when the résumé offers clues and let the user say “Undecided.”

1. What roles or industries are you looking for, and what kind of work?
2. Where would you work, what work arrangement suits you, and would you relocate?
3. When could you start, and what are your must-haves or dealbreakers?

Save answers to `Job Preferences.md`. Write “Undecided” for preferences the
user intentionally leaves open. Capture their preferred contact details and
any portfolio links in `Profile.md` if available. Leave unknown facts blank.
When two sources disagree, put the discrepancy in Open questions and ask the
user which is current. Ask for one review of the draft, then replace the plain
`Review: Pending` line with `Review: Confirmed` after the user confirms it.
A draft can stay pending between sessions.

Show the user the folder, its two editable profile files, and the
`Applications/Tracker.md` file. Save each role's notes and drafts under
`Applications/`. On later requests, reread
their files, including any edits. Use reviewed facts and stated preferences to
evaluate job fit and prepare materials. Ask about unresolved answers when they
matter for a specific application. Use the current user's confirmed contact
details and chosen résumé.
