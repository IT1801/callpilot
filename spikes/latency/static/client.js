const WIRE_SAMPLE_RATE = 16000;
const PING_INTERVAL_MS = 2000;
const MAX_EARLY_PLAYBACK_AGE_MS = 1000;
const QUESTION = "What are your branch timings?";

const elements = {
  config: document.getElementById("config"),
  start: document.getElementById("start"),
  stop: document.getElementById("stop"),
  status: document.getElementById("status"),
  turnCount: document.getElementById("turn-count"),
  log: document.getElementById("log"),
  question: document.getElementById("question"),
};
elements.question.textContent = `"${QUESTION}"`;

const session = {
  socket: null,
  audioContext: null,
  micStream: null,
  pingTimer: null,
  nextStartTime: 0,
  playingSources: [],
  latestTurnId: null,
  unreportedPlayback: null,
  completedTurns: 0,
  nextPingId: 1,
  pingSentAt: new Map(),
};

function log(line) {
  elements.log.textContent += `${line}\n`;
}

function setStatus(text) {
  elements.status.textContent = text;
}

function sendJson(message) {
  if (session.socket?.readyState === WebSocket.OPEN) session.socket.send(JSON.stringify(message));
}

async function loadConfigs() {
  const configs = await (await fetch("/configs")).json();
  for (const { name, description } of configs) {
    const option = new Option(`${name}: ${description}`, name);
    elements.config.add(option);
  }
}

function outputLatencyMs(context) {
  return ((context.outputLatency || 0) + (context.baseLatency || 0)) * 1000;
}

function playChunk(arrayBuffer) {
  const context = session.audioContext;
  const samples = new Int16Array(arrayBuffer);
  const buffer = context.createBuffer(1, samples.length, WIRE_SAMPLE_RATE);
  const channel = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;

  const isStartOfUtterance = session.nextStartTime <= context.currentTime;
  const startAt = Math.max(session.nextStartTime, context.currentTime);
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.connect(context.destination);
  source.start(startAt);
  source.onended = () => {
    session.playingSources = session.playingSources.filter((s) => s !== source);
  };
  session.playingSources.push(source);
  session.nextStartTime = startAt + buffer.duration;
  if (isStartOfUtterance) {
    const delayMs = (startAt - context.currentTime) * 1000 + outputLatencyMs(context);
    reportPlaybackStarted(delayMs);
  }
}

function reportPlaybackStarted(delayMs) {
  if (session.latestTurnId === null) {
    session.unreportedPlayback = { delayMs, recordedAt: performance.now() };
    return;
  }
  sendJson({ type: "playback_started", turn_id: session.latestTurnId, delay_ms: delayMs });
  session.latestTurnId = null;
  session.completedTurns += 1;
  elements.turnCount.textContent = String(session.completedTurns);
}

function handleTurnStart(turnId) {
  session.latestTurnId = turnId;
  const early = session.unreportedPlayback;
  session.unreportedPlayback = null;
  if (early && performance.now() - early.recordedAt < MAX_EARLY_PLAYBACK_AGE_MS) {
    reportPlaybackStarted(early.delayMs);
  }
}

function stopAllPlayback() {
  const wasPlaying = session.playingSources.length > 0;
  const stoppedAt = performance.now();
  for (const source of session.playingSources) source.stop();
  session.playingSources = [];
  session.nextStartTime = 0;
  if (wasPlaying) {
    const delayMs = performance.now() - stoppedAt + outputLatencyMs(session.audioContext);
    sendJson({ type: "playback_stopped", delay_ms: delayMs });
    log("barge-in: agent audio stopped");
  }
}

function handleTextMessage(raw) {
  const message = JSON.parse(raw);
  if (message.type === "turn_start") handleTurnStart(message.turn_id);
  else if (message.type === "clear_audio") stopAllPlayback();
  else if (message.type === "pong") recordRoundTrip(message.id);
}

function recordRoundTrip(pingId) {
  const sentAt = session.pingSentAt.get(pingId);
  if (sentAt === undefined) return;
  session.pingSentAt.delete(pingId);
  sendJson({ type: "rtt", ms: performance.now() - sentAt });
}

function startPinging() {
  session.pingTimer = setInterval(() => {
    const id = session.nextPingId++;
    session.pingSentAt.set(id, performance.now());
    sendJson({ type: "ping", id });
  }, PING_INTERVAL_MS);
}

async function startMicrophone(context) {
  await context.audioWorklet.addModule("/static/pcm-worklet.js");
  session.micStream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
  const source = context.createMediaStreamSource(session.micStream);
  const capture = new AudioWorkletNode(context, "pcm-capture");
  capture.port.onmessage = (event) => {
    if (session.socket?.readyState === WebSocket.OPEN) session.socket.send(event.data);
  };
  source.connect(capture);
}

function openSocket(configName) {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${scheme}://${location.host}/ws?config=${encodeURIComponent(configName)}`);
  socket.binaryType = "arraybuffer";
  socket.onmessage = (event) =>
    typeof event.data === "string" ? handleTextMessage(event.data) : playChunk(event.data);
  socket.onclose = () => stopSession("disconnected");
  return new Promise((resolve, reject) => {
    socket.onopen = () => resolve(socket);
    socket.onerror = () => reject(new Error("WebSocket failed to open"));
  });
}

async function startSession() {
  elements.start.disabled = true;
  setStatus("connecting");
  try {
    session.audioContext = new AudioContext();
    session.socket = await openSocket(elements.config.value);
    await startMicrophone(session.audioContext);
    startPinging();
    elements.stop.disabled = false;
    setStatus(`listening (${elements.config.value})`);
  } catch (error) {
    log(`error: ${error.message}`);
    stopSession("error");
  }
}

function stopSession(finalStatus) {
  clearInterval(session.pingTimer);
  session.micStream?.getTracks().forEach((track) => track.stop());
  session.socket?.close();
  session.audioContext?.close();
  session.socket = null;
  session.audioContext = null;
  session.nextStartTime = 0;
  session.playingSources = [];
  elements.start.disabled = false;
  elements.stop.disabled = true;
  setStatus(finalStatus);
}

elements.start.addEventListener("click", startSession);
elements.stop.addEventListener("click", () => stopSession("idle"));
loadConfigs();
