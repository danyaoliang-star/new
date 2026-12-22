<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Check, CircleAlert, Eye, EyeOff, HeartPulse, LoaderCircle, RefreshCw, Settings, ShieldCheck, X } from 'lucide-vue-next'

type Challenge = { id: string; image: string }

const props = defineProps<{
  checking: boolean
  submitting: boolean
  error?: { message: string; field?: 'credentials' | 'captcha' | 'username' | 'password' | 'name' }
  canOpenServerSettings: boolean
  requestChallenge: () => Promise<Challenge>
}>()
const emit = defineEmits<{
  submit: [credentials: { username: string; password: string; captcha_id: string; captcha_code: string; ai_consent_agreed: boolean }]
  register: [payload: { username: string; name: string; password: string; captcha_id: string; captcha_code: string; ai_consent_agreed: boolean }]
  edit: []
  serverSettings: []
}>()

const authMode = ref<'login' | 'register'>('login')
const username = ref('')
const displayName = ref('')
const password = ref('')
const confirmPassword = ref('')
const passwordVisible = ref(false)
const confirmVisible = ref(false)
const usernameField = ref<HTMLInputElement>()
const captcha = ref<Challenge>()
const captchaCode = ref('')
const captchaLoading = ref(false)
const captchaError = ref('')
const localError = ref<{ message: string; field?: 'username' | 'name' | 'password' | 'confirm' }>()
const agreed = ref(false)
const agreePromptOpen = ref(false)
const readingDoc = ref<'terms' | 'privacy' | 'ai' | null>(null)
const isRegister = computed(() => authMode.value === 'register')
const activeError = computed(() => localError.value || props.error)
const rejectedCredentials = computed(() => !isRegister.value && activeError.value?.field === 'credentials')
const rejectedUsername = computed(() => isRegister.value && activeError.value?.field === 'username')
const rejectedName = computed(() => isRegister.value && activeError.value?.field === 'name')
const rejectedPassword = computed(() => isRegister.value && activeError.value?.field === 'password')
const rejectedConfirm = computed(() => isRegister.value && localError.value?.field === 'confirm')
const rejectedCaptcha = computed(() => props.error?.field === 'captcha')

const agreementDocs: Record<'terms' | 'privacy' | 'ai', { title: string; points: string[] }> = {
  terms: {
    title: '用户服务协议',
    points: [
      '「家和」为你与家人提供健康指标记录、检验报告整理、生活计划与 AI 健康参考服务。',
      '所有 AI 回答与报告解读仅用于健康信息整理与就医沟通参考，不构成医疗诊断、处方或急症处置依据；具体诊疗请以线下医生面诊为准。',
      '请妥善保管账号密码，并确保在添加或查看家人健康档案时已获得相应成员知情与授权。',
    ],
  },
  privacy: {
    title: '隐私政策',
    points: [
      '家庭成员档案按成员独立隔离管理，不同账号仅能按授权范围访问对应成员的健康资料。',
      '报告原件、结构化指标、生活计划及个人健康记录均保存在本地服务中，不会在未经你允许的情况下向无关第三方共享。',
      '你可以随时在「我的 → 隐私与 AI 授权」中查看、修改或一键撤回所有云端 AI 授权，也可随时切换为「仅本地处理」。',
    ],
  },
  ai: {
    title: '小康 AI 健康服务说明',
    points: [
      '同意并登录后，系统将为当前尚未配置隐私策略的家庭成员默认开启小康 AI 服务，包括：报告云端识别、报告解读与健康问答、历史指标趋势对照、健康档案背景参考与长期健康记忆。',
      '向云端 AI 发送健康问题与报告指标前，系统会自动隐去姓名、出生日期等个人身份信息；报告识别结果须经你人工核对受检者后才会写入正式档案并关联历史资料。',
      '开启后日常聊天与上传报告无需重复弹窗确认；如你希望更严格控制，随时可在聊天页右上角「🛡️」或「我的 → 隐私与 AI 授权」逐项关闭或切为每次确认。',
    ],
  },
}

async function refreshCaptcha() {
  if (captchaLoading.value || props.checking || props.submitting) return
  captchaLoading.value = true
  captcha.value = undefined
  captchaCode.value = ''
  captchaError.value = ''
  try {
    captcha.value = await props.requestChallenge()
  } catch {
    captchaError.value = '验证码加载失败，请点击重试。'
  } finally {
    captchaLoading.value = false
  }
}

watch(() => props.checking, checking => { if (!checking) void refreshCaptcha() }, { immediate: true })
watch(() => props.submitting, (submitting, wasSubmitting) => {
  if (wasSubmitting && !submitting) void refreshCaptcha()
})

function switchMode(next: 'login' | 'register') {
  if (props.submitting || authMode.value === next) return
  authMode.value = next
  localError.value = undefined
  confirmPassword.value = ''
  passwordVisible.value = false
  confirmVisible.value = false
  emit('edit')
}

function onFieldInput() {
  localError.value = undefined
  emit('edit')
}

function validateRegister(): boolean {
  const account = username.value.trim()
  if (!/^[A-Za-z0-9_.-]{3,32}$/.test(account)) {
    localError.value = { field: 'username', message: '账号需为 3–32 位字母、数字、点、下划线或短横线。' }
    return false
  }
  const nick = displayName.value.trim()
  if (!nick || nick.length > 32) {
    localError.value = { field: 'name', message: '请输入 1–32 个字符的称呼或昵称。' }
    return false
  }
  if (password.value.length < 8 || !/[A-Za-z]/.test(password.value) || !/\d/.test(password.value)) {
    localError.value = { field: 'password', message: '密码至少 8 位，且需同时包含字母和数字。' }
    return false
  }
  if (password.value !== confirmPassword.value) {
    localError.value = { field: 'confirm', message: '两次输入的密码不一致，请重新核对。' }
    return false
  }
  return true
}

function doEmitSubmit() {
  if (!captcha.value) return
  passwordVisible.value = false
  confirmVisible.value = false
  if (isRegister.value) {
    emit('register', {
      username: username.value.trim(),
      name: displayName.value.trim(),
      password: password.value,
      captcha_id: captcha.value.id,
      captcha_code: captchaCode.value,
      ai_consent_agreed: agreed.value,
    })
    return
  }
  emit('submit', {
    username: username.value.trim(),
    password: password.value,
    captcha_id: captcha.value.id,
    captcha_code: captchaCode.value,
    ai_consent_agreed: agreed.value,
  })
}

function submit() {
  if (props.checking || props.submitting || !captcha.value) return
  localError.value = undefined
  const account = username.value.trim()
  if (!account) {
    username.value = ''
    nextTick(() => usernameField.value?.reportValidity())
    return
  }
  if (isRegister.value && !validateRegister()) return
  if (!agreed.value) {
    agreePromptOpen.value = true
    return
  }
  doEmitSubmit()
}

function confirmAgreeAndLogin() {
  agreed.value = true
  agreePromptOpen.value = false
  doEmitSubmit()
}
</script>

<template>
  <main class="sign-in">
    <div class="sign-in-frame">
      <aside class="sign-in-intro">
        <div class="sign-in-brand">
          <span class="brand-icon"><HeartPulse :size="24" :stroke-width="1.8" aria-hidden="true" /></span>
          <div><strong>家和</strong><span>家庭健康档案</span></div>
        </div>
        <div class="intro-copy">
          <p class="intro-title">和家人一起<br>照顾日常健康</p>
          <p class="intro-description">整理检查报告，记录指标变化。</p>
        </div>
        <div class="intro-art" aria-hidden="true">
          <HeartPulse :size="90" :stroke-width="1.15" />
        </div>
      </aside>

      <section class="sign-in-content" aria-labelledby="login-heading">
        <div class="auth-mode-tabs" role="tablist" aria-label="登录或注册">
          <button type="button" role="tab" :aria-selected="!isRegister" :class="{ active: !isRegister }"
            :disabled="submitting" @click="switchMode('login')">账号登录</button>
          <button type="button" role="tab" :aria-selected="isRegister" :class="{ active: isRegister }"
            :disabled="submitting" @click="switchMode('register')">注册新账号</button>
        </div>

        <header class="sign-in-header">
          <h1 id="login-heading">{{ isRegister ? '注册账号' : '账号登录' }}</h1>
          <p>{{ isRegister ? '创建你的专属家庭健康空间，数据独立隔离保存。' : '查看你有权限访问的家庭健康档案。' }}</p>
        </header>

        <form class="sign-in-form" aria-labelledby="login-heading" @submit.prevent="submit">
          <div class="field-group">
            <label for="login-username">账号</label>
            <div class="sign-in-field" :class="{ 'is-invalid': rejectedCredentials || rejectedUsername }">
              <input id="login-username" ref="usernameField" v-model="username" name="username" required
                autocomplete="username" autocapitalize="none" :spellcheck="false"
                :placeholder="isRegister ? '3–32 位字母、数字或下划线' : '请输入账号'"
                :readonly="submitting" :aria-invalid="rejectedCredentials || rejectedUsername || undefined"
                :aria-describedby="rejectedUsername ? 'username-error' : rejectedCredentials ? 'credentials-error' : undefined"
                @input="onFieldInput">
            </div>
            <p v-if="rejectedUsername" id="username-error" class="field-feedback is-error" role="alert">
              <CircleAlert :size="15" aria-hidden="true" />{{ activeError?.message }}
            </p>
          </div>

          <div v-if="isRegister" class="field-group">
            <label for="register-name">称呼 / 昵称</label>
            <div class="sign-in-field" :class="{ 'is-invalid': rejectedName }">
              <input id="register-name" v-model="displayName" name="name" required maxlength="32"
                autocomplete="nickname" placeholder="例如：小明、李女士"
                :readonly="submitting" :aria-invalid="rejectedName || undefined"
                :aria-describedby="rejectedName ? 'name-error' : undefined" @input="onFieldInput">
            </div>
            <p v-if="rejectedName" id="name-error" class="field-feedback is-error" role="alert">
              <CircleAlert :size="15" aria-hidden="true" />{{ activeError?.message }}
            </p>
          </div>

          <div class="field-group">
            <label for="login-password">密码</label>
            <div class="sign-in-field" :class="{ 'is-invalid': rejectedCredentials || rejectedPassword }">
              <input id="login-password" v-model="password" name="password" required
                :type="passwordVisible ? 'text' : 'password'"
                :autocomplete="isRegister ? 'new-password' : 'current-password'"
                :placeholder="isRegister ? '至少 8 位，需含字母和数字' : '请输入密码'"
                autocapitalize="none" :spellcheck="false" :readonly="submitting"
                :aria-invalid="rejectedCredentials || rejectedPassword || undefined"
                :aria-describedby="rejectedPassword ? 'password-error' : rejectedCredentials ? 'credentials-error' : undefined"
                @input="onFieldInput">
              <button class="password-toggle" type="button" :aria-label="passwordVisible ? '隐藏密码' : '显示密码'"
                :disabled="submitting" @click="passwordVisible = !passwordVisible">
                <EyeOff v-if="passwordVisible" :size="19" aria-hidden="true" />
                <Eye v-else :size="19" aria-hidden="true" />
              </button>
            </div>
            <p v-if="rejectedCredentials" id="credentials-error" class="field-feedback is-error" role="alert">
              <CircleAlert :size="15" aria-hidden="true" />{{ activeError?.message }}
            </p>
            <p v-else-if="rejectedPassword" id="password-error" class="field-feedback is-error" role="alert">
              <CircleAlert :size="15" aria-hidden="true" />{{ activeError?.message }}
            </p>
          </div>

          <div v-if="isRegister" class="field-group">
            <label for="register-confirm-password">确认密码</label>
            <div class="sign-in-field" :class="{ 'is-invalid': rejectedConfirm }">
              <input id="register-confirm-password" v-model="confirmPassword" name="confirm_password" required
                :type="confirmVisible ? 'text' : 'password'" autocomplete="new-password" placeholder="请再次输入密码"
                autocapitalize="none" :spellcheck="false" :readonly="submitting"
                :aria-invalid="rejectedConfirm || undefined"
                :aria-describedby="rejectedConfirm ? 'confirm-error' : undefined" @input="onFieldInput">
              <button class="password-toggle" type="button" :aria-label="confirmVisible ? '隐藏密码' : '显示密码'"
                :disabled="submitting" @click="confirmVisible = !confirmVisible">
                <EyeOff v-if="confirmVisible" :size="19" aria-hidden="true" />
                <Eye v-else :size="19" aria-hidden="true" />
              </button>
            </div>
            <p v-if="rejectedConfirm" id="confirm-error" class="field-feedback is-error" role="alert">
              <CircleAlert :size="15" aria-hidden="true" />{{ localError?.message }}
            </p>
          </div>

          <div class="field-group">
            <label for="login-captcha">验证码</label>
            <div class="captcha-row">
              <div class="sign-in-field" :class="{ 'is-invalid': rejectedCaptcha }">
                <input id="login-captcha" v-model="captchaCode" name="captcha_code" required minlength="5" maxlength="5"
                  autocomplete="off" autocapitalize="characters" :spellcheck="false" placeholder="输入图中字符"
                  :aria-invalid="rejectedCaptcha || undefined" aria-describedby="captcha-feedback"
                  :readonly="submitting || !captcha" @input="onFieldInput">
              </div>
              <button class="captcha-refresh" type="button" :disabled="checking || submitting || captchaLoading"
                :aria-label="captcha ? '换一张验证码' : '获取验证码'" @click="refreshCaptcha">
                <template v-if="captcha">
                  <img :src="captcha.image" width="150" height="50" alt="图形验证码">
                  <span class="captcha-refresh-icon"><RefreshCw :size="16" aria-hidden="true" /></span>
                </template>
                <LoaderCircle v-else-if="checking || captchaLoading" class="sign-in-spinner" :size="19" aria-hidden="true" />
                <span v-else>重新获取</span>
              </button>
            </div>
            <p v-if="captchaError || rejectedCaptcha" id="captcha-feedback" class="field-feedback is-error" role="alert">
              <CircleAlert :size="15" aria-hidden="true" />{{ captchaError || error?.message }}
            </p>
            <p v-else id="captcha-feedback" class="field-feedback" aria-live="polite">
              {{ checking || captchaLoading ? '正在获取验证码…' : '不区分大小写，点击图片可更换。' }}
            </p>
          </div>

          <p v-if="error && !error.field" class="sign-in-error" role="alert">
            <CircleAlert :size="17" aria-hidden="true" />{{ error.message }}
          </p>
          <div class="sign-in-submit-row">
            <button class="sign-in-submit" type="submit" :disabled="checking || submitting || !captcha">
              <LoaderCircle v-if="checking || submitting" class="sign-in-spinner" :size="19" aria-hidden="true" />
              {{ checking ? '正在检查会话…' : submitting ? (isRegister ? '正在注册…' : '正在登录…') : (isRegister ? '注册并进入' : '登录') }}
            </button>
            <span class="sign-in-announcement" role="status">{{ checking ? '正在检查会话' : submitting ? (isRegister ? '正在注册' : '正在登录') : '' }}</span>
          </div>

          <div class="sign-in-agreement">
            <button
              type="button"
              role="checkbox"
              class="agreement-radio"
              :class="{ checked: agreed }"
              :aria-checked="agreed"
              aria-label="同意用户服务协议、隐私政策和小康 AI 健康服务说明"
              @click="agreed = !agreed"
            >
              <Check v-if="agreed" :size="12" :stroke-width="3" aria-hidden="true" />
            </button>
            <p class="agreement-copy">
              <span @click="agreed = !agreed">我已阅读并同意</span>
              <button type="button" class="agreement-link" @click="readingDoc = 'terms'">《用户服务协议》</button>、
              <button type="button" class="agreement-link" @click="readingDoc = 'privacy'">《隐私政策》</button>和
              <button type="button" class="agreement-link" @click="readingDoc = 'ai'">《小康 AI 健康服务说明》</button>
            </p>
          </div>

          <p class="auth-switch-hint">
            {{ isRegister ? '已有账号？' : '还没有账号？' }}
            <button type="button" class="agreement-link" :disabled="submitting" @click="switchMode(isRegister ? 'login' : 'register')">
              {{ isRegister ? '返回账号登录' : '立即注册新账号' }}
            </button>
          </p>
        </form>

        <button v-if="canOpenServerSettings" type="button" class="sign-in-settings" @click="emit('serverSettings')">
          <Settings :size="17" aria-hidden="true" />服务器设置
        </button>
      </section>
    </div>

    <!-- Lightweight agreement confirmation sheet when user clicks Login before checking -->
    <div v-if="agreePromptOpen" class="agreement-backdrop" @click.self="agreePromptOpen = false">
      <section class="agreement-sheet" role="dialog" aria-modal="true" aria-label="服务协议与隐私保护">
        <header class="agreement-sheet-head">
          <span class="agreement-shield"><ShieldCheck :size="19" aria-hidden="true" /></span>
          <h2>服务协议与隐私保护</h2>
          <button type="button" class="agreement-close" aria-label="关闭" @click="agreePromptOpen = false"><X :size="18" /></button>
        </header>
        <p class="agreement-sheet-desc">
          为了让你顺畅使用报告识别与小康 AI 健康问答，请先阅读并同意
          <button type="button" class="agreement-link" @click="readingDoc = 'terms'">《用户服务协议》</button>、
          <button type="button" class="agreement-link" @click="readingDoc = 'privacy'">《隐私政策》</button>
          和
          <button type="button" class="agreement-link" @click="readingDoc = 'ai'">《小康 AI 健康服务说明》</button>。
          发送资料前会自动隐去姓名与出生日期，随时可在「我的 → 隐私与 AI 授权」调整或关闭。
        </p>
        <div class="agreement-sheet-actions">
          <button type="button" class="sign-in-submit agreement-primary" @click="confirmAgreeAndLogin">{{ isRegister ? '同意并注册' : '同意并登录' }}</button>
          <button type="button" class="agreement-cancel" @click="agreePromptOpen = false">暂不同意</button>
        </div>
      </section>
    </div>

    <!-- Agreement reader dialog -->
    <div v-if="readingDoc" class="agreement-backdrop" @click.self="readingDoc = null">
      <section class="agreement-sheet agreement-doc-sheet" role="dialog" aria-modal="true" :aria-label="agreementDocs[readingDoc].title">
        <header class="agreement-sheet-head">
          <h2>{{ agreementDocs[readingDoc].title }}</h2>
          <button type="button" class="agreement-close" aria-label="关闭" @click="readingDoc = null"><X :size="18" /></button>
        </header>
        <ul class="agreement-doc-list">
          <li v-for="(point, idx) in agreementDocs[readingDoc].points" :key="idx">{{ point }}</li>
        </ul>
        <div class="agreement-sheet-actions">
          <button type="button" class="sign-in-submit agreement-primary" @click="agreed = true; readingDoc = null">我知道了并同意</button>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.sign-in {
  --login-text: #1c2642;
  --login-muted: #56617c;
  --login-accent: #354bac;
  --login-border: #d8ddec;
  --login-error: #a32c3e;
  margin: 0;
  width: 100%;
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  align-items: center;
  padding: max(32px, env(safe-area-inset-top)) max(24px, env(safe-area-inset-right))
    max(32px, env(safe-area-inset-bottom)) max(24px, env(safe-area-inset-left));
  color: var(--login-text);
  background: #f5f6fc;
}

.sign-in-frame {
  display: grid;
  grid-template-columns: minmax(290px, 0.9fr) minmax(360px, 1fr);
  width: min(100%, 930px);
  margin: 0 auto;
  overflow: hidden;
  border: 1px solid #e1e4f0;
  border-radius: 24px;
  background: #fff;
  box-shadow: 0 12px 40px #1826590d;
}

.sign-in-intro {
  display: flex;
  flex-direction: column;
  position: relative;
  isolation: isolate;
  padding: clamp(32px, 4.5vw, 52px);
  overflow: hidden;
  background: linear-gradient(152deg, #eef0ff 20%, #e4e9ff 100%);
}

.sign-in-brand { display: flex; align-items: center; gap: 11px; }
.brand-icon {
  flex: 0 0 44px;
  height: 44px;
  display: grid;
  place-items: center;
  border: 1px solid #ced8fb;
  border-radius: 13px;
  background: #e4eaff;
  color: var(--login-accent);
}
.sign-in-brand strong { display: block; margin-bottom: 3px; font-size: 20px; font-weight: 700; line-height: 1.1; }
.sign-in-brand div > span { display: block; color: var(--login-muted); font-size: 12px; line-height: 1.3; }

.intro-copy { margin-top: clamp(44px, 7vh, 72px); }
.intro-title { margin: 0 0 13px; font-size: clamp(30px, 3.5vw, 42px); line-height: 1.34; font-weight: 700; }
.intro-description { margin: 0; color: var(--login-muted); font-size: 15px; }
.intro-art {
  display: grid;
  place-items: center;
  width: clamp(160px, 21vw, 220px);
  aspect-ratio: 1;
  margin: auto 0 0 auto;
  border: 1px solid #ffffff9c;
  border-radius: 50%;
  background: radial-gradient(circle, #f6f8ff 0 43%, #ffffff80 44% 60%, #ffffff30 61% 100%);
  color: #6374c8;
}

.sign-in-content {
  min-width: 0;
  width: 100%;
  padding: clamp(34px, 5vw, 58px);
  align-self: center;
}
.sign-in-header { margin-bottom: 22px; }
.sign-in-header h1 { margin: 0 0 8px; letter-spacing: 0; font-size: clamp(28px, 3.2vw, 36px); font-weight: 700; line-height: 1.2; }
.sign-in-header p { margin: 0; color: var(--login-muted); font-size: 14px; }

.auth-mode-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
  padding: 4px;
  margin-bottom: 20px;
  border-radius: 12px;
  background: #f1f3fa;
}
.auth-mode-tabs button {
  min-height: 38px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--login-muted);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease, box-shadow 0.16s ease;
}
.auth-mode-tabs button.active {
  background: #ffffff;
  color: var(--login-accent);
  box-shadow: 0 1px 4px rgba(24, 38, 89, 0.08);
}
.auth-switch-hint {
  margin: 4px 0 0;
  text-align: center;
  font-size: 13px;
  color: var(--login-muted);
}

.sign-in-form { display: grid; gap: 16px; }
.field-group { display: grid; min-width: 0; gap: 7px; }
.sign-in-form label { font-size: 14px; font-weight: 600; color: var(--login-text); }
.sign-in-field {
  display: flex;
  align-items: center;
  min-width: 0;
  min-height: 51px;
  border: 1px solid var(--login-border);
  border-radius: 11px;
  background: #fff;
}
.sign-in-field:focus-within { border-color: #6379d0; box-shadow: 0 0 0 2px #dee6fd; }
.sign-in-field.is-invalid { border-color: #c85f6d; }
.sign-in-field.is-invalid:focus-within { box-shadow: 0 0 0 2px #fae1e6; }
.sign-in-field input {
  flex: 1;
  width: 100%;
  padding: 11px 13px;
  border: 0;
  border-radius: inherit;
  outline: 0;
  background: transparent;
  color: var(--login-text);
  font-size: 16px;
}
.sign-in-field input::placeholder { color: #68728a; opacity: 1; }
.password-toggle {
  flex: 0 0 44px;
  min-height: 44px;
  border: 0;
  padding: 0;
  background: transparent;
  color: var(--login-muted);
}
.password-toggle:focus-visible { outline-offset: -3px; }

.captcha-row { display: grid; grid-template-columns: minmax(0, 1fr) clamp(131px, 40%, 170px); gap: 8px; }
.captcha-refresh {
  gap: 0;
  min-width: 0;
  min-height: 51px;
  padding: 0;
  overflow: hidden;
  border: 1px solid #deddf1;
  border-radius: 11px;
  background: #efedfd;
  color: var(--login-accent);
  font-size: 13px;
}
.captcha-refresh img { flex: 1; width: 100%; height: 47px; min-width: 0; object-fit: contain; }
.captcha-refresh-icon {
  flex: 0 0 35px;
  display: grid;
  align-self: stretch;
  place-items: center;
  border-left: 1px solid #deddf1;
  background: #ffffff70;
}
.field-feedback, .sign-in-error {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--login-muted);
}
.field-feedback svg, .sign-in-error svg { flex-shrink: 0; margin-top: 1px; }
.field-feedback.is-error, .sign-in-error { color: var(--login-error); }
.sign-in-error {
  padding: 9px 11px;
  border: 1px solid #f0d4d9;
  border-radius: 9px;
  background: #fff3f5;
  font-size: 13px;
}

.sign-in-submit-row { margin-top: 4px; }
.sign-in-submit {
  width: 100%;
  min-height: 50px;
  border-radius: 11px;
  color: #fff;
  background: var(--login-accent);
  font-size: 16px;
  font-weight: 600;
}
.sign-in-submit:disabled { opacity: 0.7; }
.sign-in-spinner { animation: sign-in-spin 1s linear infinite; }
@keyframes sign-in-spin { to { transform: rotate(360deg); } }
.sign-in-announcement { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.sign-in-settings {
  display: flex;
  min-height: 44px;
  margin: 12px auto 0;
  padding: 0 10px;
  color: var(--login-muted);
  background: transparent;
  font-size: 13px;
}

.sign-in-agreement {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin-top: 14px;
  padding: 0 2px;
}
.agreement-radio {
  flex: none;
  width: 18px;
  height: 18px;
  min-height: 18px;
  margin-top: 2px;
  padding: 0;
  border-radius: 50%;
  border: 1.5px solid #b9c3d8;
  background: #ffffff;
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}
.agreement-radio.checked {
  background: #2563eb;
  border-color: #2563eb;
}
.agreement-copy {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.65;
  color: #6b768c;
}
.agreement-copy > span {
  cursor: pointer;
}
.agreement-link {
  display: inline;
  padding: 0;
  border: 0;
  background: transparent;
  color: #2563eb;
  font-size: inherit;
  font-weight: 500;
  line-height: inherit;
  vertical-align: baseline;
}
.agreement-link:hover {
  text-decoration: underline;
  filter: none;
}

.agreement-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(3px);
  display: flex;
  align-items: flex-end;
  justify-content: center;
  padding: 16px;
}
@media (min-width: 600px) {
  .agreement-backdrop {
    align-items: center;
  }
}
.agreement-sheet {
  width: min(100%, 400px);
  background: #ffffff;
  color: #141824;
  border-radius: 22px;
  padding: 20px 20px 18px;
  box-shadow: 0 18px 48px rgba(15, 23, 42, 0.22);
}
.agreement-sheet-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}
.agreement-sheet-head h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: #141824;
  flex: 1;
}
.agreement-shield {
  width: 34px;
  height: 34px;
  border-radius: 11px;
  background: #eef4ff;
  color: #2563eb;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.agreement-close {
  width: 32px;
  height: 32px;
  min-height: 32px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #f1f4f9;
  color: #5d6583;
}
.agreement-sheet-desc {
  margin: 0 0 18px;
  font-size: 13.5px;
  line-height: 1.65;
  color: #4e5969;
}
.agreement-doc-list {
  margin: 0 0 18px;
  padding-left: 18px;
  display: grid;
  gap: 10px;
  font-size: 13.5px;
  line-height: 1.65;
  color: #3a4354;
}
.agreement-sheet-actions {
  display: grid;
  gap: 8px;
}
.agreement-primary {
  width: 100%;
  min-height: 44px;
  border-radius: 13px;
  background: #2563eb;
  color: #ffffff;
  font-size: 15px;
  font-weight: 650;
}
.agreement-cancel {
  width: 100%;
  min-height: 38px;
  padding: 6px;
  border: 0;
  background: transparent;
  color: #6b768c;
  font-size: 13.5px;
  font-weight: 500;
}
.agreement-cancel:hover {
  color: #141824;
  filter: none;
}

@media (max-width: 760px) {
  .sign-in {
    align-items: start;
    padding: max(clamp(29px, 5.5vh, 52px), env(safe-area-inset-top)) max(25px, env(safe-area-inset-right))
      max(24px, env(safe-area-inset-bottom)) max(25px, env(safe-area-inset-left));
    background: #f8f9fd;
  }
  .sign-in-frame {
    grid-template-columns: minmax(0, 1fr);
    width: min(100%, 406px);
    overflow: visible;
    border: 0;
    border-radius: 0;
    background: transparent;
    box-shadow: none;
  }
  .sign-in-intro { padding: 0; overflow: visible; background: transparent; }
  .intro-copy, .intro-art { display: none; }
  .sign-in-content { padding: 0; margin-top: 33px; }
  .sign-in-header { margin-bottom: 22px; }
}

@media (max-width: 355px) {
  .sign-in { padding-inline: max(18px, env(safe-area-inset-left)) max(18px, env(safe-area-inset-right)); }
}

@media (prefers-reduced-motion: reduce) {
  .sign-in-spinner { animation: none; }
}
</style>
