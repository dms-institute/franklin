import { renderComparison, vehicleControls } from "./vehicles.mjs";

const vehicle = document.querySelector("#vehicle-comparison");
const controls = vehicleControls(vehicle);
const current = () => Object.fromEntries(controls.map(input => [input.name, input.valueAsNumber]));
const chat = document.querySelector("#auto-chat-form");
const messages = document.querySelector("#auto-messages");
const provider = document.querySelector("#auto-provider");
const endpoint = document.querySelector("#auto-endpoint");
const model = document.querySelector("#auto-model");
const key = document.querySelector("#auto-key");
const history = [];
const endpoints = {
  ollama: "http://127.0.0.1:11434/v1",
  "lm-studio": "http://127.0.0.1:1234/v1",
  compatible: "http://127.0.0.1:8000/v1",
};

function message(role, text) {
  const line = document.createElement("p");
  line.className = role;
  line.textContent = `${role === "user" ? "You" : "Franklin"} · ${text}`;
  messages.append(line);
  messages.scrollTop = messages.scrollHeight;
}

function apply(inputs) {
  if (!inputs || Array.isArray(inputs) || typeof inputs !== "object") {
    throw new Error("The configuration must contain an inputs object.");
  }
  const updates = Object.entries(inputs).map(([name, value]) => {
    const input = controls.find(control => control.name === name);
    if (!input || !Number.isFinite(value) || value < Number(input.min) || value > Number(input.max)) {
      throw new Error(`Invalid value for ${name}.`);
    }
    return [input, value];
  });
  for (const [input, value] of updates) input.value = value;
}

async function compare() {
  const last = await renderComparison(vehicle);
  const [baseline, candidate] = last.loads;
  return `At ${current().speed} km/h, estimated drag is ${baseline.drag_n.toFixed(1)} N for the baseline and ${candidate.drag_n.toFixed(1)} N for the candidate.`;
}

async function modelReply(prompt) {
  if (!model.value.trim()) throw new Error("Enter the model ID in AI connection.");
  const url = new URL(endpoint.value.trim().replace(/\/+$/, "") + "/chat/completions");
  const loopback = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname);
  if (url.username || url.password || url.search || url.hash ||
      !(url.protocol === "https:" || (loopback && url.protocol === "http:"))) {
    throw new Error("Use an HTTPS API base URL or an HTTP loopback server.");
  }
  const system = {
    role: "system",
    content: `You are Franklin Auto. Return only JSON with optional string reply, optional object inputs, and optional boolean compare. Inputs may only update existing numeric keys with explicitly specified values. Ask for missing measurements. Set compare true to run the Classical drag and fixed-gear RPM sweep. Do not invent results. Current inputs: ${JSON.stringify(current())}. Limits: ${JSON.stringify(controls.map(input => [input.name, Number(input.min), Number(input.max)]))}. Units: speed km/h, density kg/m³, tireDiameter m, frontalArea m². Example values are synthetic until the user supplies measurements.`,
  };
  const user = { role: "user", content: prompt };
  const headers = { "Content-Type": "application/json" };
  if (key.value.trim()) headers.Authorization = `Bearer ${key.value.trim()}`;
  const response = await fetch(url, {
    method: "POST", headers, redirect: "error", credentials: "omit",
    signal: AbortSignal.timeout(120000),
    body: JSON.stringify({ model: model.value.trim(), messages: [system, ...history.slice(-10), user], stream: false }),
  });
  if (!response.ok) throw new Error(`Model server returned HTTP ${response.status}.`);
  const data = await response.json();
  const content = data.choices?.[0]?.message?.content;
  if (typeof content !== "string") throw new Error("The model server returned no text.");
  const reply = JSON.parse(content.trim().replace(/^```(?:json)?\s*|\s*```$/gi, ""));
  if (!reply || typeof reply !== "object" || Array.isArray(reply)) throw new Error("Expected a model response object.");
  if (reply.inputs !== undefined) apply(reply.inputs);
  const result = reply.compare === true ? await compare() : "";
  const answer = [typeof reply.reply === "string" ? reply.reply : "", result].filter(Boolean).join("\n");
  if (!answer) throw new Error("The model did not return a reply or a comparison.");
  history.push(user, { role: "assistant", content: answer });
  if (history.length > 10) history.splice(0, history.length - 10);
  return answer;
}

provider.addEventListener("change", () => {
  document.querySelector("#auto-connection").hidden = provider.value === "offline";
  endpoint.value = endpoints[provider.value] ?? "";
  key.value = "";
  history.length = 0;
});
endpoint.addEventListener("change", () => {
  key.value = "";
  history.length = 0;
});

chat.addEventListener("submit", async event => {
  event.preventDefault();
  const prompt = chat.elements.message.value.trim();
  if (!prompt) return;
  const button = chat.querySelector("button");
  button.disabled = true;
  provider.disabled = true;
  chat.reset();
  message("user", prompt);
  try {
    if (/^export configuration$/i.test(prompt)) {
      message("assistant", JSON.stringify({ schema: "franklin-auto-1", inputs: current() }, null, 2));
    } else if (prompt.startsWith("{")) {
      const configuration = JSON.parse(prompt);
      if (configuration.schema !== "franklin-auto-1") throw new Error("Use Configuration JSON exported from Franklin Auto.");
      apply(configuration.inputs);
      message("assistant", await compare());
    } else if (provider.value !== "offline") {
      message("assistant", await modelReply(prompt));
    } else if (/^compare( the)?( example)? configurations?[.!]?$/i.test(prompt)) {
      message("assistant", await compare());
    } else {
      message("assistant", "Try “Compare the example configurations,” paste Configuration JSON from Maintenance, or choose a model in AI connection.");
    }
  } catch (error) {
    message("assistant", error instanceof TypeError
      ? "Could not reach the model server. Check the address and allow this site in its CORS settings."
      : error.message);
  } finally {
    provider.disabled = false;
    button.disabled = false;
  }
});

message("assistant", "Compare the example configurations, or connect your AI to change the vehicle and run a comparison.");
