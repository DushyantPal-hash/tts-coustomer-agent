const form = document.querySelector("#generator");
const scriptInput = document.querySelector("#script");
const customerGender = document.querySelector("#customer-gender");
const agentGender = document.querySelector("#agent-gender");
const counter = document.querySelector("#counter");
const generateButton = document.querySelector("#generate");
const sampleButton = document.querySelector("#sample");
const statusMessage = document.querySelector("#status");
const result = document.querySelector("#result");
const languageResults = document.querySelector("#language-results");

scriptInput.addEventListener("input", () => {
  counter.textContent = `${scriptInput.value.length.toLocaleString()} / 10,000`;
});

function showLanguages(jobId, languages, voiceChoices) {
  languageResults.replaceChildren();
  for (const language of languages) {
    const card = document.createElement("article");
    card.className = "language-card";

    const cardTop = document.createElement("div");
    cardTop.className = "language-card-top";

    const code = document.createElement("span");
    code.className = "language-code";
    code.textContent = language.code.toUpperCase();

    const title = document.createElement("div");
    const heading = document.createElement("h3");
    heading.textContent = language.name;
    const voiceSummary = document.createElement("p");
    voiceSummary.textContent = `${capitalize(voiceChoices.customer)} customer · ${capitalize(voiceChoices.agent)} agent`;
    title.append(heading, voiceSummary);
    cardTop.append(code, title);

    const player = document.createElement("audio");
    player.controls = true;
    player.preload = "none";
    player.src = `/api/audio/${jobId}/${language.code}`;
    player.setAttribute("aria-label", `${language.name} audio preview`);

    const download = document.createElement("a");
    download.className = "download";
    download.href = `/api/download/${jobId}/${language.code}`;
    download.download = `freevoice-${language.code}.mp3`;
    download.textContent = `Download ${language.name} MP3`;

    card.append(cardTop, player, download);
    languageResults.append(card);
  }
}

function capitalize(value) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

sampleButton.addEventListener("click", () => {
  scriptInput.value = [
    "Customer: We run a small agency with 12 sales agents. Our budget is ₹15,000 per year.",
    "",
    "Agent: I'd be happy to help. Would you like a demo at 3 PM on Thursday?",
  ].join("\n");
  scriptInput.dispatchEvent(new Event("input"));
  scriptInput.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  statusMessage.classList.remove("error");
  statusMessage.classList.add("loading");
  statusMessage.textContent = "Detecting language, translating, and generating four tracks...";
  generateButton.disabled = true;

  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: scriptInput.value,
        customer_gender: customerGender.value,
        agent_gender: agentGender.value,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Audio generation failed.");

    showLanguages(data.job_id, data.languages, data.voices);
    result.hidden = false;
    statusMessage.textContent = "All four language tracks are ready.";
  } catch (error) {
    statusMessage.textContent = error.message || "Audio generation failed.";
    statusMessage.classList.add("error");
  } finally {
    generateButton.disabled = false;
    statusMessage.classList.remove("loading");
  }
});
