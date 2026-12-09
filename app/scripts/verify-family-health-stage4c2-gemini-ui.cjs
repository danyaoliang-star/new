// Stage 4C.2 real Gemini end-to-end Chrome verification (real OCR + real analysis + real medical review, zero mocks).
process.env.PW_TEST_SCREENSHOT_NO_FONTS_READY = '1'
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')

const base = new URL(process.env.FAMILY_HEALTH_TEST_URL)
if (base.hostname !== '127.0.0.1') throw new Error('Loopback fixture required')
const url = endpoint => new URL(endpoint, base).href
const output = process.env.FAMILY_HEALTH_UI_OUTPUT
const button = (scope, name) => scope.getByRole('button', { name, exact: typeof name === 'string' })
const nav = page => page.getByRole('navigation', { name: '主导航' })
const root = url('/api/v1/members/3/')

async function ok(response) {
  assert.equal(response.status(), 200, await response.text())
  return response.json()
}
async function photo(page, filename) {
  if (!output) return
  await fs.mkdir(output, { recursive: true })
  await page.screenshot({ path: path.join(output, filename) })
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.FAMILY_HEALTH_BROWSER || undefined, headless: true })
  const errors = []
  try {
    const page = await browser.newPage({ viewport: { width: 1240, height: 930 } })
    page.setDefaultTimeout(35000)
    page.on('pageerror', err => errors.push(err.message))

    const ready = await ok(await page.request.get(url('/stage4c1-fixture/ready')))
    assert.equal(ready.test, true)
    assert.equal(ready.model_mode, 'gemini')
    assert.equal(ready.harness_enabled, false)

    await page.goto(base.href)
    await page.getByLabel('账号', { exact: true }).fill('demo')
    await page.getByLabel('密码', { exact: true }).fill('Health2026!')
    await page.getByAltText('图形验证码').waitFor()
    await page.getByLabel('验证码', { exact: true }).fill('ACD23')
    await button(page, '登录').click()
    await nav(page).waitFor()

    // Switch to 本人 profile and go to 小康
    await button(nav(page), '我的').click()
    await button(page, '我的家人').click()
    await button(page.locator('.member-grid'), /本人.*演示档案/).click()
    await button(nav(page), '小康').click()

    // Generate synthetic lab report PNG (abnormal LDL-C 3.85 mmol/L > 3.40, HDL-C 1.32 mmol/L, Report date 2025-11-18)
    const pngBase64 = await page.evaluate(() => {
      const canvas = document.createElement('canvas')
      canvas.width = 860
      canvas.height = 360
      const ctx = canvas.getContext('2d')
      ctx.fillStyle = '#ffffff'
      ctx.fillRect(0, 0, canvas.width, canvas.height)
      ctx.fillStyle = '#111111'
      ctx.font = 'bold 22px sans-serif'
      ctx.fillText('SYNTHETIC LIPID LAB REPORT - 4C2 E2E', 30, 44)
      ctx.font = '20px sans-serif'
      ctx.fillText('Report date: 2025-11-18', 30, 92)
      ctx.fillText('Analyte                         Result         Unit          Reference', 30, 146)
      ctx.fillRect(30, 162, 800, 2)
      ctx.fillText('LDL-C (Fasting)                  3.85 H        mmol/L        0.00-3.40', 30, 212)
      ctx.fillText('HDL-C (Fasting)                  1.32          mmol/L        1.00-2.00', 30, 268)
      return canvas.toDataURL('image/png').split(',')[1]
    })
    const reportBytes = Buffer.from(pngBase64, 'base64')
    const fileName = '4c2-synthetic-lipid-2025-11-18.png'

    // 1. Attach report in chat + 1-click opt-in for Gemini Vision OCR + send
    await page.getByLabel('小康报告文件上传').setInputFiles({ name: fileName, mimeType: 'image/png', buffer: reportBytes })
    await page.getByLabel(/上传后立即使用 Gemini 云端识别原件/).check()
    const uploadWait = page.waitForResponse(res => res.url().includes('/members/3/reports') && res.request().method() === 'POST')
    await button(page, '发送消息').click()
    const uploadResp = await uploadWait
    assert.equal(uploadResp.status(), 200)
    const uploadedReport = (await uploadResp.json()).reports[0]
    const reportId = uploadedReport.id

    // Verify original file preserved byte-for-byte
    const storedBytes = await (await page.request.get(root + `reports/${reportId}/file`)).body()
    assert.deepEqual(storedBytes, reportBytes, 'Original report file must be preserved byte-for-byte')

    // 2. Wait for real Gemini Vision OCR to complete right inside chat (no page jump!)
    const reportCard = page.locator('.chat-report-card').last()
    await reportCard.waitFor()
    await button(reportCard, '核对指标并入档').waitFor({ timeout: 90000 })
    await reportCard.locator('.chat-abnormal-list').waitFor()
    await photo(page, '01-chat-ocr-done-abnormal-preview.png')

    // Verify unconfirmed OCR data has NOT written to trusted observations yet
    const obsBeforeConfirm = await ok(await page.request.get(root + 'observations'))
    assert.equal(obsBeforeConfirm.some(row => row.report_id === reportId), false, 'Unverified OCR must not enter trusted observations')

    // 3. Inline verification inside chat via ReportReview (no jump to 病历夹)
    await button(reportCard, '核对指标并入档').click()
    const reviewDialog = page.getByRole('dialog', { name: '报告指标校对' })
    await reviewDialog.waitFor()
    const dateInput = reviewDialog.getByLabel('本次检查／报告日期')
    if (!(await dateInput.inputValue())) await dateInput.fill('2025-11-18')
    await reviewDialog.getByLabel(/我已核对所属成员、日期及所选指标/).check()
    await reviewDialog.getByRole('button', { name: /确认入档/ }).click()
    await button(reviewDialog, '让小康分析已确认指标').waitFor({ timeout: 20000 })
    await photo(page, '02-chat-inline-review-confirmed.png')

    // Verify confirmed indicators entered trusted observations
    const obsAfterConfirm = await ok(await page.request.get(root + 'observations'))
    const confirmedObs = obsAfterConfirm.filter(row => row.report_id === reportId)
    assert.ok(confirmedObs.length >= 1, 'Confirmed indicators must be saved to observations')

    // 4. Trigger fixed medical analysis directly from inline review -> consent modal -> real Gemini analysis + real medical review!
    await button(reviewDialog, '让小康分析已确认指标').click()
    const consentDialog = page.getByRole('dialog', { name: '确认发送给 AI' })
    await consentDialog.waitFor()
    await consentDialog.getByLabel(/同时发送与问题相关的历史指标/).check()
    await consentDialog.getByLabel(/同时发送本次问题相关、已确认的健康档案/).check()
    const analysisRespWait = page.waitForResponse(res => res.url().endsWith('/assistant/messages') && res.request().method() === 'POST', { timeout: 120000 })
    await button(consentDialog, '确认发送').click()
    const analysisResp = await analysisRespWait
    assert.equal(analysisResp.status(), 200)
    await page.locator('.chat-composer textarea:enabled').waitFor({ timeout: 120000 })

    const analysisReply = page.locator('.chat-message.assistant').last()
    const analysisText = await analysisReply.innerText()
    assert.ok(analysisText.includes('3.85') || analysisText.includes('低密度脂蛋白'), 'Analysis reply must reference abnormal LDL-C reading')
    assert.equal(analysisText.includes('这次没有足够依据给出可靠的个人结论'), false, 'Analysis must not degrade to empty fallback')
    await analysisReply.getByText(/全部报告读数与计算|个人健康数据/).first().waitFor()
    await photo(page, '03-chat-real-gemini-report-analysis.png')

    const reportAfterAnalysis = await ok(await page.request.get(root + `reports/${reportId}`))
    const revBeforeFollowup = reportAfterAnalysis.revision

    // 5. Follow-up question on the same report in the same conversation (must NOT re-run OCR!)
    await page.getByLabel('向小康提问').fill('为什么低密度脂蛋白偏高？平时饮食要注意什么？')
    await button(page, '发送消息').click()
    await consentDialog.waitFor()
    await consentDialog.getByLabel(/同时发送本次问题相关、已确认的健康档案/).check()
    const followupRespWait = page.waitForResponse(res => res.url().endsWith('/assistant/messages') && res.request().method() === 'POST', { timeout: 120000 })
    await button(consentDialog, '确认发送').click()
    const followupResp = await followupRespWait
    assert.equal(followupResp.status(), 200)
    await page.locator('.chat-composer textarea:enabled').waitFor({ timeout: 120000 })

    const followupReply = page.locator('.chat-message.assistant').last()
    const followupText = await followupReply.innerText()
    assert.ok(followupText.length > 40, 'Follow-up answer must be substantive')
    await photo(page, '04-chat-report-followup.png')

    const reportAfterFollowup = await ok(await page.request.get(root + `reports/${reportId}`))
    assert.equal(reportAfterFollowup.revision, revBeforeFollowup, 'Follow-up Q&A must not re-run OCR on the report')

    const counts = await ok(await page.request.get(url('/stage4c1-fixture/counts')))
    assert.deepEqual(errors, [])
    console.log(JSON.stringify({
      result: 'PASS',
      reportId,
      ocrStatus: reportAfterAnalysis.ocr_status,
      ocrEngine: reportAfterAnalysis.ocr_engine,
      reportDate: reportAfterAnalysis.report_date,
      confirmedIndicators: confirmedObs.length,
      noReOcrOnFollowup: reportAfterFollowup.revision === revBeforeFollowup,
      analysisPreview: analysisText.slice(0, 180),
      followupPreview: followupText.slice(0, 140),
      counts,
      pageErrors: 0,
    }, null, 2))
  } finally {
    await browser.close()
  }
}

main().catch(err => {
  console.error(err)
  process.exit(1)
})
