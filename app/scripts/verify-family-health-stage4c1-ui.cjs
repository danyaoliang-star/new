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
const modal = page => page.locator('dialog[open]')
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
async function login(page, username) {
  await page.goto(base.href)
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill('Health2026!')
  await page.getByAltText('图形验证码').waitFor()
  await page.getByLabel('验证码', { exact: true }).fill('ACD23')
  await button(page, '登录').click()
  await nav(page).waitFor()
}
async function chooseSelf(page) {
  await button(nav(page), '我的').click()
  await button(page, '我的家人').click()
  await button(page.locator('.member-grid'), /本人.*演示档案/).click()
}
async function sendLocal(page, text) {
  await button(page, '本地档案').click()
  await page.getByLabel('向小康提问').fill(text)
  const wait = page.waitForResponse(res => res.url().endsWith('/assistant/messages') && res.request().method() === 'POST')
  await button(page, '发送消息').click()
  const res = await wait
  assert.equal(res.status(), 200)
  await page.locator('.chat-composer textarea:enabled').waitFor()
  return page.locator('.chat-message.user').filter({ hasText: text }).last()
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.FAMILY_HEALTH_BROWSER || undefined, headless: true })
  const errors = []
  try {
    const desktop = await browser.newPage({ viewport: { width: 1240, height: 930 } })
    const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    for (const page of [desktop, mobile]) {
      page.setDefaultTimeout(18000)
      page.on('pageerror', err => errors.push(err.message))
    }

    const ready = await ok(await desktop.request.get(url('/stage4c1-fixture/ready')))
    assert.deepEqual(ready, {
      test: true,
      database: 'synthetic-stage4c1.db',
      model_mode: 'controlled',
      harness_enabled: false,
    })
    const counts = () => desktop.request.get(url('/stage4c1-fixture/counts')).then(ok)

    await login(desktop, 'demo')
    await chooseSelf(desktop)
    await button(nav(desktop), '小康').click()

    // 1. Selective natural memory prompt: normal questions & out-of-scope must NOT show memory save hint banner.
    const ordinaryTurn = await sendLocal(desktop, '原发性高血压日常饮食要注意什么？')
    assert.equal(await ordinaryTurn.getByRole('button', { name: '在对话内核对并保存', exact: true }).count(), 0)
    const scopeTurn = await sendLocal(desktop, 'Redis 为何响应这么快？')
    assert.equal(await scopeTurn.getByRole('button', { name: '在对话内核对并保存', exact: true }).count(), 0)

    // 2. Noteworthy statement triggers gentle inline prompt -> inline extraction -> confirm 1, reject 1 without page jump!
    const factsBefore = await ok(await desktop.request.get(root + 'health-facts'))
    const confirmedCountBefore = factsBefore.facts.filter(f => f.confirmation === 'confirmed').length

    const statement = '家里老人情况我顺便提一句：我爸几年前查出过2型糖尿病，我妈早年得过胆囊炎。'
    const statementTurn = await sendLocal(desktop, statement)
    await button(statementTurn, '在对话内核对并保存').waitFor()
    await photo(desktop, '01-desktop-gentle-memory-hint.png')
    await button(statementTurn, '在对话内核对并保存').click()

    const extractPanel = desktop.getByRole('region', { name: '从对话提取记忆' })
    await extractPanel.waitFor()
    await extractPanel.getByLabel('我同意向 Gemini 发送逐次选定的对话原句').check()
    await button(extractPanel, '保存外传同意').click()
    assert.equal(await extractPanel.getByLabel('将发送的原句').inputValue(), statement)
    await extractPanel.getByLabel('本次发送这段原句').check()
    await button(extractPanel, '提取待确认记忆').click()
    await extractPanel.getByText(/已提取 2 条待确认记录/).waitFor()

    // Before user confirmation, formal confirmed facts in DB remain unchanged.
    const factsAfterExtract = await ok(await desktop.request.get(root + 'health-facts'))
    assert.equal(factsAfterExtract.facts.filter(f => f.confirmation === 'confirmed').length, confirmedCountBefore)
    assert.equal(factsAfterExtract.facts.filter(f => f.confirmation === 'pending').length, 2)

    // Confirm father's 2型糖尿病, reject mother's 胆囊炎 right inside the chat screen.
    const t2dCard = desktop.getByRole('article', { name: '2型糖尿病', exact: true })
    await button(t2dCard, '核对记录').click()
    await modal(desktop).getByLabel('我已核对来源和记录内容').check()
    await button(modal(desktop), '保存记录').click()
    await modal(desktop).waitFor({ state: 'hidden' })

    const cholCard = desktop.getByRole('article', { name: '胆囊炎', exact: true })
    await button(cholCard, '拒绝候选').click()
    await modal(desktop).getByLabel('拒绝原因').fill('本次仅核对父亲糖尿病记录')
    await button(modal(desktop), '确认拒绝候选').click()
    await modal(desktop).waitFor({ state: 'hidden' })

    const processedSummary = desktop.getByRole('region', { name: '本次对话已处理记录' })
    await processedSummary.waitFor()
    await processedSummary.getByText(/家族病史 · 2型糖尿病/).waitFor()
    await processedSummary.getByText(/归属成员：我 · 信息主体：父亲/).waitFor()
    await processedSummary.getByText(/已确认入档（生效中 · 未经临床核验）/).waitFor()
    await processedSummary.getByText(/已拒绝候选（未写入正式档案）/).waitFor()
    await button(processedSummary, '定位到档案卡片').waitFor()
    assert.equal(await button(processedSummary, '定位原对话消息').count(), 2)
    await photo(desktop, '02-desktop-inline-confirmed-feedback.png')

    // 3. Cross-session local family history readback -> clickable fact_sources -> jump to original conversation & archive card!
    await button(desktop, '新建对话').click()
    const beforeLocalReadback = await counts()
    await sendLocal(desktop, '我爸以前得过什么病？')
    assert.equal((await counts()).model, beforeLocalReadback.model)
    const localReply = desktop.locator('.chat-message.assistant').last()
    await localReply.getByText('引用的健康档案').click()
    await localReply.getByText(/父亲 · 2型糖尿病/).waitFor()
    await button(localReply, '查看档案记录').waitFor()
    await button(localReply, '打开原对话').waitFor()
    await photo(desktop, '03-desktop-local-readback-provenance.png')

    // Jump straight to original conversation inside chat!
    await button(localReply, '打开原对话').click()
    await desktop.locator('.chat-message.user').filter({ hasText: statement }).waitFor()

    // 4. Cross-session AI implicit personal risk consultation + unified outbound preview + 409 scope-expansion re-confirmation!
    await button(desktop, '新建对话').click()
    await button(desktop, 'AI').click()
    const riskQuestion = '结合我的情况，平时在控糖和代谢方面有什么需要特别留意的隐患吗？'
    await desktop.getByLabel('向小康提问').fill(riskQuestion)
    await button(desktop, '发送消息').click()

    const consentDialog = desktop.getByRole('dialog', { name: '确认发送给 AI' })
    await consentDialog.waitFor()
    await consentDialog.getByLabel(/同时发送本次问题相关/).check()
    const previewBox = consentDialog.getByRole('region', { name: '实际发送资料范围预览' })
    await previewBox.getByText(/父亲 · 2型糖尿病/).waitFor()
    // Unrelated seeded mother's CAD or knee injury must NOT appear in diabetes/glucose risk preview!
    assert.equal(await previewBox.getByText(/早发冠心病|合成膝部旧伤/).count(), 0)
    await photo(desktop, '04-desktop-outbound-preview-parity.png')

    // Mutate archive while consent dialog is open (expand relevant outbound scope) -> must trigger HTTP 409 & re-open preview with 0 model calls!
    const beforeStaleSend = await counts()
    await ok(await desktop.request.post(root + 'health-facts', {
      data: {
        kind: 'family_history',
        record_type: 'family_condition',
        data: { name: '糖尿病前期', relationship: '母亲' },
        source: { kind: 'self_report' },
        confirm: true,
      },
    }))
    const staleAttempt = desktop.waitForResponse(res => res.url().endsWith('/assistant/messages') && res.request().method() === 'POST')
    await button(consentDialog, '确认发送').click()
    assert.equal((await staleAttempt).status(), 409)
    assert.equal((await counts()).model, beforeStaleSend.model)

    // Consent modal automatically re-opens with alert and refreshed outbound scope including newly added fact!
    await consentDialog.getByRole('alert').waitFor()
    await previewBox.getByText(/母亲 · 糖尿病前期/).waitFor()
    await photo(desktop, '05-desktop-scope-changed-reconfirm.png')

    const freshSend = desktop.waitForResponse(res => res.url().endsWith('/assistant/messages') && res.request().method() === 'POST')
    await button(consentDialog, '确认发送').click()
    assert.equal((await freshSend).status(), 200)
    await desktop.locator('.chat-composer textarea:enabled').waitFor()
    const afterFreshSend = await counts()
    assert.equal(afterFreshSend.model, beforeStaleSend.model + 1)
    assert.equal(afterFreshSend.last_outbound_fact_ids.length, 2)

    const aiReply = desktop.locator('.chat-message.assistant').last()
    await aiReply.getByText('引用的健康档案').click()
    await button(aiReply, '查看档案记录').first().click()
    const archiveRegion = desktop.getByRole('region', { name: '结构化健康档案' })
    await archiveRegion.waitFor()

    // 5. Mobile (390x844) layout, cross-account author privacy & revocation blocking!
    await login(mobile, 'demo')
    await chooseSelf(mobile)
    await button(nav(mobile), '小康').click()
    const mobileTurn = await sendLocal(mobile, '我对花生过敏。')
    await button(mobileTurn, '在对话内核对并保存').click()
    await mobile.getByRole('region', { name: '从对话提取记忆' }).waitFor()
    const mobileOverflow = await mobile.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
    assert.equal(mobileOverflow, false, 'Mobile 390px inline extraction must not overflow horizontally')
    await photo(mobile, '06-mobile-inline-extraction.png')

    const grant = await ok(await desktop.request.post(root + 'grants', { data: { username: 'family', scope: 'read' } }))
    const grants = await ok(await desktop.request.get(root + 'grants'))
    const grantId = grant.id || grants.find(g => g.scope === 'read').id

    const delegatePage = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    delegatePage.setDefaultTimeout(18000)
    delegatePage.on('pageerror', err => errors.push(err.message))
    await login(delegatePage, 'family')
    await chooseSelf(delegatePage)
    await button(nav(delegatePage), '小康').click()
    await sendLocal(delegatePage, '家族病史有哪些？')
    const delegateReply = delegatePage.locator('.chat-message.assistant').last()
    await delegateReply.getByText('引用的健康档案').click()
    await button(delegateReply, '查看档案记录').first().waitFor()
    assert.equal(await button(delegateReply, '打开原对话').count(), 0, 'Delegate account must not see owner original conversation link')
    await photo(delegatePage, '07-mobile-delegate-provenance-privacy.png')

    await ok(await desktop.request.delete(root + 'grants/' + grantId))
    assert.equal((await delegatePage.request.get(root + 'health-facts')).status(), 403)
    await delegatePage.close()

    assert.deepEqual(errors, [])
    console.log(JSON.stringify({ result: 'PASS', counts: await counts(), pageErrors: 0 }))
  } finally {
    await browser.close()
  }
}

main().catch(err => {
  console.error(err)
  process.exit(1)
})
