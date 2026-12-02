import { test, expect, type Page } from "@playwright/test";
import type { ExperimentResult } from "../../src/types/contracts";

async function run(page: Page) {
  await page.getByRole("button", { name: "确认配置", exact: true }).click();
  const button = page.getByRole("button", { name: "▶ 运行实验", exact: true });
  await expect(button).toBeEnabled();
  const response = page.waitForResponse(
    (r) =>
      r.url().endsWith("/experiments/run") && r.request().method() === "POST",
  );
  await button.click();
  const http = await response;
  expect(http.status()).toBe(200);
  const result = (await http.json()).data as ExperimentResult;
  await expect(page.getByTestId("run-id")).toHaveText(result.run_id);
  return result;
}
async function seek(page: Page, value: number) {
  await page
    .getByLabel("回放进度")
    .evaluate((input: HTMLInputElement, next) => {
      input.value = String(next);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }, value);
}
test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "检查后端连接" }),
  ).toContainText("已连接");
});

for (const [algorithm, name] of [
  ["bubble_sort", "冒泡排序"],
  ["insertion_sort", "插入排序"],
  ["quick_sort", "快速排序"],
  ["merge_sort", "归并排序"],
]) {
  test(`${name}: real HTTP run, every snapshot, metrics, and SQLite readback`, async ({
    page,
    request,
  }) => {
    await page.getByRole("button", { name, exact: true }).click();
    await page.locator("#values").fill("3, -1, 3, 0");
    const result = await run(page);
    expect(result.config.algorithm).toBe(algorithm);
    expect(result.output).toEqual([-1, 0, 3, 3]);
    expect(result.validation.valid).toBe(true);
    await expect(page.getByTestId("result-output")).toHaveText("[-1, 0, 3, 3]");
    await expect(page.getByTestId("metric-comparisons")).toHaveText(
      String(result.metrics.comparisons),
    );
    for (let i = 0; i < result.trace.length; i++) {
      await seek(page, i + 1);
      const shown = await page
        .locator(".bar-group")
        .evaluateAll((bars) =>
          bars.map((bar) => Number(bar.getAttribute("data-value"))),
        );
      expect(shown).toEqual(result.trace[i].array);
    }
    await expect(page.getByTestId("event-label")).toHaveText("排序完成");
    const saved = await request.get(`/api/v1/experiments/${result.run_id}`);
    expect((await saved.json()).data).toEqual(result);
    await page.getByRole("button", { name: "回查", exact: true }).click();
    await expect(
      page.getByText("已从 SQLite 回查。", { exact: false }),
    ).toBeVisible();
  });
}

test("pause, resume, step, reset, speed, and config invalidation", async ({
  page,
}) => {
  const result = await run(page);
  await page.getByRole("button", { name: "单步 →" }).click();
  await expect(page.getByTestId("step-counter")).toHaveText(
    `事件 1 / ${result.trace.length}`,
  );
  await page.getByRole("button", { name: "▶ 播放", exact: true }).click();
  await expect
    .poll(async () => Number(await page.getByLabel("回放进度").inputValue()))
    .toBeGreaterThan(1);
  await page.getByRole("button", { name: "Ⅱ 暂停", exact: true }).click();
  const paused = await page.getByLabel("回放进度").inputValue();
  await page.waitForTimeout(750);
  expect(await page.getByLabel("回放进度").inputValue()).toBe(paused);
  await page.getByLabel("播放速度").selectOption("8");
  await page.getByRole("button", { name: "▶ 播放", exact: true }).click();
  await expect
    .poll(async () => Number(await page.getByLabel("回放进度").inputValue()))
    .toBeGreaterThan(Number(paused));
  await page.getByLabel("重置动画").click();
  await expect(page.getByLabel("回放进度")).toHaveValue("0");
  await page.locator("#seed").fill("9");
  await expect(
    page.getByRole("button", { name: "▶ 运行实验", exact: true }),
  ).toBeDisabled();
  await expect(page.getByTestId("run-id")).toHaveText(result.run_id);
});

test("switch away from quick sort without stale parameters, then revise seed and values", async ({
  page,
}) => {
  await page.getByRole("button", { name: "快速排序", exact: true }).click();
  await page.getByLabel("枢轴策略", { exact: true }).selectOption("random");
  expect((await run(page)).config.parameters).toEqual({
    pivot_strategy: "random",
    seed: 7,
  });
  await page.getByRole("button", { name: "归并排序", exact: true }).click();
  expect((await run(page)).config.parameters).toEqual({});
  await page.locator("#values").fill("4, 1, 2");
  await page.locator("#seed").fill("99");
  const result = await run(page);
  expect(result.config.input?.seed).toBe(99);
  expect(result.output).toEqual([1, 2, 4]);
});

test("empty array, bad local input, size limit, and metrics-only execution", async ({
  page,
}) => {
  await page.locator("#values").fill("3,,1");
  await page.getByRole("button", { name: "确认配置", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("安全整数");
  await page.locator("#values").fill("");
  expect((await run(page)).output).toEqual([]);
  await page.getByLabel("数据来源").selectOption("generated");
  await page.getByLabel("数据规模", { exact: true }).fill("41");
  await page.getByRole("button", { name: "确认配置", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("40");
  await page.getByLabel("开启排序动画", { exact: false }).uncheck();
  const result = await run(page);
  expect(result.input).toHaveLength(41);
  expect(result.trace).toHaveLength(0);
  await expect(
    page.getByRole("button", { name: "▶ 播放", exact: true }),
  ).toBeDisabled();
});

test("real HTTP 404 and 409 retain request ID and provide recovery", async ({
  page,
  request,
}) => {
  await page.getByLabel("历史实验回查").fill("missing-run");
  await page.getByRole("button", { name: "回查", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("HTTP 404");
  await expect(page.getByRole("alert")).toContainText("请求 ID");
  const confirmation = page.waitForResponse(
    (r) =>
      r.url().endsWith("/conversations") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "确认配置", exact: true }).click();
  const session = (await (await confirmation).json()).data;
  await request.post(`/api/v1/conversations/${session.session_id}/revise`, {
    data: { changes: { "input.values": [9, 2] } },
  });
  await page.getByRole("button", { name: "▶ 运行实验", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("HTTP 409");
  await expect(
    page.getByRole("button", { name: "▶ 运行实验", exact: true }),
  ).toBeDisabled();
  await run(page);
});

test("network failure is visible and does not discard the question", async ({
  page,
}) => {
  await page.route("**/api/v1/chat", (route) => route.abort("failed"));
  await page.getByRole("button", { name: "知识问答", exact: true }).click();
  await page.getByLabel("输入算法问题").fill("快速排序最坏情况是什么？");
  await page.getByRole("button", { name: "发送 ↑" }).click();
  await expect(page.getByRole("alert")).toContainText("NETWORK_ERROR");
  await expect(page.getByLabel("输入算法问题")).toHaveValue(
    "快速排序最坏情况是什么？",
  );
});

test("real BGE/FAISS chat and desktop/mobile screenshots", async ({
  page,
}, testInfo) => {
  test.skip(
    !process.env.E2E_REAL_CHAT,
    "Requires the real BGE model; no mock fallback",
  );
  test.setTimeout(180_000);
  await page.getByRole("button", { name: "快速排序", exact: true }).click();
  await page.getByLabel("枢轴策略", { exact: true }).selectOption("random");
  const result = await run(page);
  await seek(page, Math.min(4, result.trace.length));
  await page.getByRole("button", { name: "知识问答", exact: true }).click();
  await page.getByLabel("输入算法问题").fill("快速排序最坏情况是什么？");
  const chatResponse = page.waitForResponse((r) => r.url().endsWith("/chat"), {
    timeout: 130_000,
  });
  await page.getByRole("button", { name: "发送 ↑" }).click();
  const response = await chatResponse;
  expect(response.status()).toBe(200);
  const data = (await response.json()).data;
  expect(data.sources.length).toBeGreaterThan(0);
  await expect(page.getByTestId("message-assistant")).toContainText(
    data.answer,
  );
  await expect(page.getByTestId("message-assistant")).toContainText(
    data.sources[0],
  );
  await page.screenshot({
    path: testInfo.outputPath("desktop.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: testInfo.outputPath("mobile.png"),
    fullPage: true,
  });
});
