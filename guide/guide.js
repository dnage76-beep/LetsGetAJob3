"use strict";

const tabs = [
  ["Claude Code", "Get Claude ready"],
  ["Workspace", "Make a home for your job search"],
  ["Résumé & LinkedIn", "Bring in your experience"],
  ["Job preferences", "Decide what you want next"],
  ["Review profile", "Review once, then use it"],
];
const step = document.querySelector("#step");
const nav = document.querySelector("#steps");
const announcement = document.querySelector("#announcement");
const refresh = document.querySelector("#refresh");
const copyChat = document.querySelector("#copy-chat");
let state = {};
let active = 0;
let sourcesReviewed = false;
let checking = false;
let unavailable = false;

try {
  sourcesReviewed = localStorage.getItem("lgaj3-sources-reviewed") === "true";
} catch {
  // The guide still works for this visit when storage is blocked.
}

function command(text) {
  return '<div class="command"><code>' + text + '</code><button class="quiet copy" type="button">Copy</button></div>';
}

function screens() {
  const folder = "lets get a job";
  return [
    {
      intro: "Install and sign into Claude Code first. You can set up the browser later.",
      body: `<ol class="instructions">
        <li>Open Terminal and run the check below.</li>
        <li>If Terminal can’t find Claude, follow the <a href="https://code.claude.com/docs/en/setup" target="_blank" rel="noopener">official install guide</a> for your system.</li>
        <li>Run <code>claude auth login</code> and finish signing in yourself if needed. Then select <b>Check status</b>.</li>
      </ol>${command("claude --version\nclaude auth status")}
      <details><summary>Already signed in but the check still fails?</summary>
      <p>Run the two commands in Terminal. If they work there, stop and restart this guide from that same Terminal so it can find Claude.</p></details>`,
      status: {ready: "Claude Code is signed in.", missing: "Claude Code is missing from this Terminal’s PATH.", "sign-in": "Claude Code is installed. Sign in to continue.", unknown: "Couldn’t verify Claude. Check its status in Terminal."}[state.claude],
    },
    {
      intro: "Create “lets get a job” on your Desktop for your profile, résumé, drafts, and tracker.",
      body: `<ol class="instructions">
        <li>In a separate Terminal tab, open the project folder and create your workspace.</li>
        <li>Start Claude from the same folder so it loads the project instructions.</li>
      </ol>${command("python3 app.py onboard")}
      ${command(`claude --permission-mode auto --add-dir "$HOME/Desktop/${folder}"`)}
      <details><summary>Auto isn’t available or the Desktop has a different path?</summary>
      <p>Rerun the Claude command without <code>--permission-mode auto</code> and approve routine actions as they come up.
      Use <code>python3 app.py onboard --desktop PATH</code> for a different Desktop, then use the folder it prints with <code>--add-dir</code>. This guide checks the default Desktop.</p></details>`,
      status: state.workspace ? `Found your saved workspace in Desktop / ${folder}.`
        : state.legacy_workspace ? "Run setup to copy missing files from your previous workspace."
        : "Waiting for your Desktop workspace.",
    },
    {
      intro: "Claude can draft your profile from a résumé and the LinkedIn details you choose to share.",
      body: `<ol class="instructions">
        <li>Paste the prompt below into the Claude session you just opened. Pick a résumé if it finds several.</li>
        <li>For live LinkedIn, connect <a href="https://code.claude.com/docs/en/chrome" target="_blank" rel="noopener">Claude in Chrome</a> with <code>/chrome</code>. Sign into LinkedIn yourself and open your own profile.</li>
        <li>When you’re done adding sources, check the box below. You can continue with a résumé alone or enter your experience manually.</li>
      </ol>${command("Set up my job search. Find my résumé, ask how I want to share LinkedIn, and ask what jobs I want.")}
      <details><summary>Missing résumé, browser access, or LinkedIn?</summary>
      <p>Give Claude the file path if it can’t find your résumé. Share a PDF or paste your LinkedIn sections if Chrome access is unavailable. You can also skip LinkedIn and fill in the profile yourself.</p></details>`,
      status: state.resume ? "A résumé copy is saved in your workspace." : "No résumé copy detected. You can still continue.",
    },
    {
      intro: "The first round takes three questions. You can change your answers anytime.",
      body: `<ol class="instructions">
        <li>What kinds of roles or industries interest you?</li>
        <li>Where would you work, and do you prefer remote, hybrid, or on-site?</li>
        <li>When can you start? What are your must-haves or dealbreakers?</li>
      </ol><p>Answer in Claude, or edit <b>Job Preferences.md</b> in any text editor. Write “Undecided” in a field you’re still thinking about.</p>`,
      status: state.preferences ? "At least one job preference is saved." : "Waiting for a saved job preference.",
    },
    {
      intro: "Check the facts Claude pulled from your sources before using your profile.",
      body: `<ol class="instructions">
        <li>Open <b>Profile.md</b> and check contact details, roles, dates, and the open questions. Check for extra <code>.txt</code> or <code>(1)</code> in either filename.</li>
        <li>Tell Claude it’s approved, or replace the existing review line with <code>Review: Confirmed</code>.</li>
        <li>Share a posting with Claude when you’re ready. Keep notes and drafts under <b>Applications</b> and update <b>Tracker.md</b> as you go.</li>
      </ol>${command("Review this job posting against my profile and preferences: [paste the job URL]")}
      <details><summary>How do I come back later?</summary>
      <p>Run <code>python3 app.py guide</code> again. Your editable files stay on the Desktop and the guide rechecks them each time.</p></details>`,
      status: state.profile_confirmed ? "Your profile is confirmed." : "Waiting for your profile review.",
    },
  ];
}

function render(animate = false) {
  const complete = [state.claude === "ready", state.workspace, sourcesReviewed, state.preferences, state.profile_confirmed];
  const completed = complete.filter(Boolean).length;
  document.querySelector("#count").textContent = `${completed} of ${tabs.length} steps complete`;
  document.querySelector("#progress").value = completed;

  [...nav.children].forEach((button, index) => {
    button.classList.toggle("done", Boolean(complete[index]));
    button.firstElementChild.textContent = complete[index] ? "✓" : index + 1;
    button.setAttribute("aria-label", tabs[index][0] + (complete[index] ? ", complete" : ""));
    if (active === index) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
  });

  const counts = state.applications;
  if (unavailable) document.querySelector("#jobs").textContent = "Local connection paused. Check status to retry.";
  else if (!("applications" in state)) document.querySelector("#jobs").textContent = "Checking local activity…";
  else if (!counts || Object.values(counts).every(count => !count)) {
    document.querySelector("#jobs").textContent = "No tracked applications yet.";
  } else {
    const labels = {selected: "Selected", in_progress: "In progress", blocked: "Blocked", ready_for_review: "Ready for review", submitted: "Submitted"};
    document.querySelector("#jobs").textContent = Object.entries(counts).map(([key, count]) => `${labels[key] || key} ${count}`).join(" · ");
  }

  const screen = screens()[active];
  const text = unavailable ? "Guide offline. Restart it from Terminal and check status again." : screen.status || "Checking local status…";
  if (!animate && step.dataset.active === String(active)) {
    const status = step.querySelector(".statusline");
    if (status.textContent !== text) status.textContent = text;
    return;
  }
  step.dataset.active = active;
  step.innerHTML = `<div class="${animate ? "enter" : ""}">
    <p class="step-index">Step ${active + 1} of ${tabs.length}</p>
    <h2 id="step-heading" tabindex="-1">${tabs[active][1]}</h2>
    <p class="intro">${screen.intro}</p>
    ${screen.body}
    <div class="statusline">${text}</div>
    <div class="controls">
      ${active === 2 ? `<label class="check-label"><input type="checkbox" id="sources" ${sourcesReviewed ? "checked" : ""}> I’m done adding sources</label>` :
        active > 0 ? '<button class="quiet" type="button" data-go="-1">Back</button>' : '<span></span>'}
      ${active < tabs.length - 1 ? '<button class="primary" type="button" data-go="1">Next: ' + tabs[active + 1][0] + '</button>' :
        '<button class="primary" type="button" data-check>Check progress</button>'}
    </div></div>`;
}

function go(index) {
  active = index;
  render(true);
  document.querySelector("#step-heading").focus();
}

async function checkStatus(announce = false) {
  if (checking) return;
  checking = true;
  try {
    const response = await fetch("api/status", {cache: "no-store"});
    if (!response.ok) throw new Error("Status unavailable");
    state = await response.json();
    unavailable = false;
  } catch {
    unavailable = true;
  } finally {
    checking = false;
    render();
    if (announce) {
      announcement.textContent = unavailable ? "Status unavailable." : "Local status checked. " + document.querySelector("#count").textContent;
    }
  }
}

tabs.forEach(([label], index) => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "stage";
  button.innerHTML = `<span class="badge" aria-hidden="true"></span><span>${label}</span>`;
  button.addEventListener("click", () => go(index));
  nav.append(button);
});

step.addEventListener("click", async event => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.go) go(active + Number(button.dataset.go));
  if ("check" in button.dataset) checkStatus(true);
  if (button.classList.contains("copy")) {
    const code = button.previousElementSibling;
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Copied";
      announcement.textContent = "Copied to clipboard.";
      setTimeout(() => { button.textContent = "Copy"; }, 1400);
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(code);
      selection.removeAllRanges();
      selection.addRange(range);
      announcement.textContent = "Text selected. Copy it using your keyboard.";
    }
  }
});

step.addEventListener("change", event => {
  if (event.target.id !== "sources") return;
  sourcesReviewed = event.target.checked;
  try {
    localStorage.setItem("lgaj3-sources-reviewed", String(sourcesReviewed));
  } catch {
    // The checkbox still counts for this visit.
  }
  render();
});

refresh.addEventListener("click", () => checkStatus(true));
copyChat.addEventListener("click", async () => {
  try {
    const response = await fetch("claude-chat.txt");
    if (!response.ok) throw new Error("Starter prompt unavailable");
    await navigator.clipboard.writeText(await response.text());
    copyChat.textContent = "Copied";
    announcement.textContent = "Paste the starter prompt into Claude chat.";
    setTimeout(() => { copyChat.textContent = "Copy starter prompt"; }, 1800);
  } catch {
    window.location.assign("claude-chat.txt");
  }
});
render();
checkStatus();
setInterval(() => { if (!document.hidden) checkStatus(); }, 15000);
