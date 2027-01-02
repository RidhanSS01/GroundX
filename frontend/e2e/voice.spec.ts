import { expect, test, type Page } from "@playwright/test";
import { loginViaApi, noHorizontalScroll, seriousAxeViolations, setTheme, stack, student } from "./helpers";

// The whole voice path in a real browser: Chrome's fake microphone, the real worklet, WebSocket,
// server session and playback. The speech engines are fakes (VOICE_MODE=fake) that read the words out
// of the audio bytes, so the test swaps the microphone's beeps for such audio on its way to the server.
test.use({
  launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=user-gesture-required"] },
});

const FRAME = 640;
const RATE = 16000;

/** The same bytes as encode_speech() in backend/app/voice/fakes.py. */
function encodeSpeech(text: string): Buffer {
  const tone = (ms: number) => {
    const pcm = Buffer.alloc(Math.floor((RATE * ms) / 1000) * 2);
    for (let i = 0; i < pcm.length / 2; i++) pcm.writeInt16LE(Math.round(Math.sin((2 * Math.PI * 220 * i) / RATE) * 0.3 * 32767), i * 2);
    return pcm;
  };
  const payload = Buffer.from(text, "utf8");
  const length = Buffer.alloc(2);
  length.writeUInt16LE(payload.length);
  return Buffer.concat([tone(160), Buffer.from("GXFAKE\x00\x01", "latin1"), length, payload, Buffer.alloc(payload.length % 2), tone(70 * text.split(" ").length)]);
}

async function voicePage(page: Page) {
  const wire = { queue: Buffer.alloc(0), frames: 0, badFrames: 0, loudFrames: 0, firstFrameAt: 0, lastFrameAt: 0, control: [] as string[], audioBytes: 0 };
  await page.routeWebSocket(/\/ws\/voice$/, (ws) => {
    const server = ws.connectToServer();
    ws.onMessage((message) => {
      if (typeof message === "string") {
        wire.control.push(JSON.parse(message).type);
        return server.send(message);
      }
      wire.frames++;
      wire.firstFrameAt ||= Date.now();
      wire.lastFrameAt = Date.now();
      if (message.length !== FRAME) wire.badFrames++;
      if (message.some((b) => b !== 0)) wire.loudFrames++;
      const frame = Buffer.alloc(FRAME);
      wire.queue.copy(frame, 0, 0, FRAME);
      wire.queue = wire.queue.subarray(FRAME);
      server.send(frame);
    });
    server.onMessage((message) => {
      if (typeof message !== "string") wire.audioBytes += message.length;
      ws.send(message);
    });
  });
  return { wire, say: (text: string) => { wire.queue = Buffer.concat([wire.queue, encodeSpeech(text)]); } };
}

const bar = (page: Page) => page.getByRole("region", { name: "Voice mode" });

test.describe("voice", () => {
  test("ask out loud, hear and read the answer, talk over the next one, then type again", async ({ browser }) => {
    const s = student(2);
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, s.email, s.password);
    const page = await context.newPage();
    const { wire, say } = await voicePage(page);
    await page.goto(`${stack().web}/chat`);
    await page.getByRole("button", { name: "Start voice mode" }).click();
    await expect(bar(page).getByText("Listening", { exact: true })).toBeVisible();

    say("How does Bellman-Ford handle negative edge weights?");
    await expect(page.getByText("GroundX · grounded in")).toBeVisible({ timeout: 30_000 });
    await expect(bar(page).getByText("Speaking", { exact: true })).toBeVisible();
    await expect(bar(page).getByText("Listening", { exact: true })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("How does Bellman-Ford handle negative edge weights?").first()).toBeVisible();
    await expect(page).toHaveURL(/\/chat\/[0-9a-f]{32}$/);
    expect(wire.audioBytes).toBeGreaterThan(0);

    // What the microphone really sent: whole 20 ms frames, in real time, with sound in them.
    expect(wire.badFrames).toBe(0);
    expect(wire.loudFrames).toBeGreaterThan(0);
    const msPerFrame = (wire.lastFrameAt - wire.firstFrameAt) / (wire.frames - 1);
    expect(msPerFrame).toBeGreaterThan(18);
    expect(msPerFrame).toBeLessThan(22);

    await page.getByRole("button", { name: /How this was answered/ }).click();
    await expect(page.getByRole("region", { name: "Voice timing" }).getByText("Time to first audio")).toBeVisible();

    // Barge-in: speak while the (slow, long) answer is being spoken.
    say("Explain Dijkstra's algorithm step by step [[fake:slow]]");
    await expect(bar(page).getByText("Speaking", { exact: true })).toBeVisible({ timeout: 30_000 });
    say("How does Kafka partition messages?");
    await expect(page.getByText("Answer interrupted. What is shown is incomplete.")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText("How does Kafka partition messages?").first()).toBeVisible();
    await expect(bar(page).getByText("Listening", { exact: true })).toBeVisible({ timeout: 30_000 });
    expect(wire.control).toEqual(["start"]);           // it was the voice that interrupted, not a button

    await page.getByRole("button", { name: "End voice mode" }).click();
    await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeFocused();
    const sent = wire.frames;
    await page.waitForTimeout(300);
    expect(wire.frames).toBe(sent);                    // the microphone is closed
    await page.reload();
    await expect(page.getByText("How does Kafka partition messages?").first()).toBeVisible();
    await context.close();
  });

  test("Stop answer, mute and leaving the chat", async ({ browser }) => {
    const s = student(4);
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await loginViaApi(context, s.email, s.password);
    const page = await context.newPage();
    const { wire, say } = await voicePage(page);
    await page.goto(`${stack().web}/chat`);
    await page.getByRole("button", { name: "Start voice mode" }).click();
    await expect(bar(page).getByText("Listening", { exact: true })).toBeVisible();
    say("Explain Dijkstra's algorithm step by step [[fake:slow]]");
    await expect(bar(page).getByText("Speaking", { exact: true })).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: "Stop answer" }).click();
    await expect(bar(page).getByText("Listening", { exact: true })).toBeVisible();
    expect(wire.control).toEqual(["start", "interrupt"]);

    await page.getByRole("button", { name: "Mute" }).click();
    await expect(bar(page).getByText("Microphone muted")).toBeVisible();
    await page.waitForTimeout(300);
    const loud = wire.loudFrames, all = wire.frames;
    await page.waitForTimeout(1500);                   // the fake microphone beeps every second
    expect(wire.loudFrames).toBe(loud);
    expect(wire.frames).toBeGreaterThan(all);          // silence still flows, so the session stays open

    await page.getByRole("button", { name: "New chat" }).first().click();
    await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeVisible();
    await expect(page.getByText("What do you want to study?")).toBeVisible();
    await context.close();
  });

  for (const theme of ["dark", "light"] as const) {
    test(`the voice bar is accessible and fits a phone, ${theme} theme`, async ({ browser }) => {
      const context = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: theme });
      await setTheme(context, theme);
      const page = await context.newPage();
      await voicePage(page);
      await page.goto(`${stack().web}/chat`);
      await page.getByRole("button", { name: "Start voice mode" }).click();
      await expect(bar(page).getByText("Listening", { exact: true })).toBeVisible();
      expect(await seriousAxeViolations(page)).toEqual([]);
      await noHorizontalScroll(page);
      if (process.env.E2E_SCREENSHOTS) await page.screenshot({ path: `e2e-screens/voice-${theme}.png` });
      await context.close();
    });
  }
});
