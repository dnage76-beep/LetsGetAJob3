<p align="center">
  <img src="guide/logo.png" width="104" height="104" alt="">
</p>

# LetsGetAJob3

Set up a job search in Claude chat. Put your résumé, LinkedIn details, and job
preferences in one editable Desktop folder, then use that profile to evaluate
postings and prepare applications.

## Start in Claude chat

1. Sign in to [Claude chat](https://claude.ai/new).
2. Copy the starter prompt below into a new chat. You can share the prompt as
   plain text with someone who doesn't have the repo.
3. Attach your résumé if you want, answer Claude’s questions, and review the
   drafts. Save them as `Profile.md` and `Job Preferences.md`. Check that
   your editor or browser hasn’t added `.txt` or `(1)` to the names.
   [Upload files to Claude](https://support.claude.com/en/articles/8241126-upload-files-to-claude)

```text
Help me set up my job search with LetsGetAJob3. Run onboarding here in chat
and ask one short question at a time. If I already shared a draft or say I'm
continuing, use the latest files or ask me to paste or attach them. Pick up
at the first missing step.

For a new setup, start by asking me to attach my résumé or skip it. Let me
know that chat attachments go to Claude and I can remove sensitive details
first. Ask whether I want to share a LinkedIn PDF or paste sections from my
profile. I will sign in and fetch that information myself. Let me continue
without either source, and keep birth dates, government ID numbers,
passwords, and verification codes out of the chat and files.

If I share a résumé, walk me through checking how an applicant tracking
system reads it. Talk to me directly and confidently, one step at a time,
and open with "Thanks for using LetsGetAJob3." Have me drop my résumé PDF
into the free OpenResume parser at https://www.open-resume.com/resume-parser
and tell you what it got wrong. For each problem, name the likely layout
cause and give one fix. Never change my facts. I can skip this.

Ask about my preferences in three turns: roles and type of work, locations
and work arrangement, then timing and priorities. Offer “Undecided” as an
answer. Use only facts I share, note sources beside each section, flag
conflicts, and leave unknown facts blank.

Draft two Markdown files. In Profile.md, include Contact and links,
Experience, Education and credentials, Skills and projects, and Open
questions. In Job Preferences.md, use bullet fields called Roles or
industries, Type of work, Preferred locations, Work arrangement, Relocation
or commute limits, Earliest start date, Must-haves, and Dealbreakers. If I
pause, give me the draft so far. Start Profile.md with the heading and a
single plain line reading Review: Pending. Show me a short review and
replace that line with Review: Confirmed only after I confirm it.

Give me the files to download, or give me each document in a separate
Markdown code block. This chat can use the files I share here. I will save
them as Profile.md and Job Preferences.md with no added .txt or (1). Help me
create a folder named exactly "lets get a job" on my Desktop. If I have a
previous job search folder, help me copy over missing files and preserve my
edits. Put a copy of my résumé under Resumes/.

When we work on a job, give me role notes and drafts to save under
Applications/ and keep my editable Applications/Tracker.md up to date. It
should list the employer, role, stage, and next step. Use this folder as my
source of truth and ask for my latest edits in a new chat. Leave account
sign-ins, repository code changes, GitHub writes, messages, and final
application submissions to me.
```

## Optional local setup and progress

Use Claude Code chat if you want Claude to find a résumé on your Desktop and
save the files for you. From this project folder, run `python3 app.py guide` to
open the visual companion and check Claude Code sign-in. Follow its workspace
instructions, then tell Claude **“Set up my job search.”** Choose Auto when
available for routine approvals. Manual mode works too.
[Claude Code setup](https://code.claude.com/docs/en/setup) · [Claude Code permissions](https://code.claude.com/docs/en/permissions)

For live LinkedIn in Claude Code, connect the Claude in Chrome extension with
`/chrome`, sign into LinkedIn yourself, and open your profile.
[Claude in Chrome setup](https://code.claude.com/docs/en/chrome)

## Your files and progress

Use **Desktop → lets get a job** for day-to-day work. Open the Markdown files
in any text editor, or ask Claude to update them. Local setup copies missing
profile and résumé files from earlier workspaces and preserves existing edits.

| File or folder | What it holds |
|---|---|
| `Profile.md` | Contact details, experience, education, skills, and open questions |
| `Job Preferences.md` | Target roles, work locations, timing, and dealbreakers |
| `Resumes/` | A copy of the résumé you choose |
| `Applications/` | Role notes, drafts, and an editable `Tracker.md` |

Reopen the guide any time to check progress. You mark the résumé and LinkedIn
step done after adding the sources you want. The guide detects Claude sign-in,
saved files, profile confirmation, and counts from the local application ledger.
If you use iCloud Desktop, this folder may sync through iCloud.

## Prepare and track an application

Share a posting and ask Claude to compare it with your reviewed profile and
preferences. For a role you want to pursue, Claude can help prepare answers and
a résumé. With browser access it can assist with forms. You handle sign-ins,
signatures, certifications, and final submission.

Use only your own reviewed facts and selected résumé. Save job notes and drafts
under `Applications/`, and update `Tracker.md` when an application stage changes.

```sh
python3 app.py doctor
python3 app.py status --summary
python3 app.py show 1
```

Use `doctor` to check your setup, `status --summary` to list application IDs,
and `show` with an ID from your list to see its details.

## Get the project

Clone the repository using GitHub’s **Code** menu, then open it in Terminal:

```sh
cd LetsGetAJob3
python3 app.py guide
```

The guide needs Python 3 and a browser. Use `python3 app.py guide --port 8744`
if the default port is busy, or `python3 app.py onboard --desktop PATH` if your
Desktop lives elsewhere. The visual progress panel checks the default Desktop.
Poppler’s `pdftotext` is used for résumé PDF checks in the application ledger.

New local ledgers live in `.state/` inside the workspace. If an older ledger
exists in Application Support, the tool continues using it to preserve history.
Keep all workspace files outside Git.

[Onboarding workflow](ONBOARDING.md) · [Application runbook](RUNBOOK.md)

## Verify a change

```sh
python3 -m unittest -q
```
