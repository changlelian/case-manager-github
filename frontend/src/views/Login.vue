<template>
  <div
    class="login-container"
    :style="{ '--login-cover': `url(${loginIndustrialWorkshop})` }"
  >
    <LoginGoldStream />
    <section class="login-intro" aria-labelledby="platform-title">
      <p class="eyebrow" lang="en">AOTAI <span></span> INTELLIGENT TESTING</p>
      <h1 id="platform-title" class="gilded">AI测试管理平台</h1>
      <p class="intro-copy">从用例编写到自动执行，让每一次测试都有迹可循。</p>
      <ol class="automation-flow gilded" aria-label="AI 自动化测试流程">
        <li>
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <path d="M23 16v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h10M9 11h5M9 16h8M9 21h5" />
            <path d="M23 2c.8 5.2 1.8 6.2 7 7-5.2.8-6.2 1.8-7 7-.8-5.2-1.8-6.2-7-7 5.2-.8 6.2-1.8 7-7Z" />
          </svg>
          用例管理
        </li>
        <li>
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <rect x="5" y="3" width="22" height="16" rx="2" />
            <path d="m14 8 5 3-5 3zM16 19v5M5 26v-2h22v2M16 24v2" />
            <path stroke-width="3.5" d="M5 28h.01M16 28h.01M27 28h.01" />
          </svg>
          AI 自动化测试
        </li>
        <li>
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <path d="M13 28H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h15a2 2 0 0 1 2 2v6M9 10h9M9 15h5M9 20h2" />
            <circle cx="22" cy="22" r="7.5" />
            <path d="m20.5 19 4.5 3-4.5 3z" />
          </svg>
          报告回放
        </li>
      </ol>
    </section>

    <el-card class="login-card">
      <div class="brand">
        <span class="logo-img" role="img" aria-label="AOTAI"></span>
        <span class="brand-name gilded">山东奥太电气有限公司</span>
      </div>
      <h2 id="login-title" class="gilded">账号登录</h2>
      <el-form :model="form" @submit.prevent="handleLogin" size="large" aria-labelledby="login-title">
        <el-form-item>
          <el-input 
            v-model="form.username" 
            placeholder="用户名" 
            :prefix-icon="User"
            aria-label="用户名"
            autocomplete="username"
          />
        </el-form-item>
        <el-form-item>
          <el-input 
            v-model="form.password" 
            type="password" 
            placeholder="密码" 
            :prefix-icon="Lock"
            aria-label="密码"
            autocomplete="current-password"
            show-password
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">
            登录
          </el-button>
        </el-form-item>
      </el-form>
      <div class="login-footer">
        <span>研发：焊研二十五部@连常乐</span>
        <div class="login-release">
          <span class="login-version">版本 v{{ appVersion }}</span>
          <span>构建日期 <time :datetime="buildDate">{{ buildDate }}</time></span>
        </div>
      </div>
    </el-card>

    <el-dialog
      v-model="changePasswordVisible"
      title="修改密码"
      width="min(400px, 94vw)"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      :show-close="false"
    >
      <el-alert
        title="安全提醒"
        type="warning"
        description="系统检测到您使用的是初始密码或重置密码，必须修改密码后才能继续使用。新密码必须包含大小写字母且不少于6位。"
        :closable="false"
        show-icon
        style="margin-bottom: 20px"
      />
      <el-form 
        ref="passwordFormRef"
        :model="passwordForm" 
        :rules="passwordRules" 
        label-width="80px"
      >
        <el-form-item label="原密码" prop="old_password">
          <el-input 
            v-model="passwordForm.old_password" 
            type="password" 
            show-password
            placeholder="请输入当前登录密码"
          />
        </el-form-item>
        <el-form-item label="新密码" prop="new_password">
          <el-input 
            v-model="passwordForm.new_password" 
            type="password" 
            show-password
            placeholder="不少于6位，包含大小写字母"
          />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirm_password">
          <el-input 
            v-model="passwordForm.confirm_password" 
            type="password" 
            show-password
            placeholder="请再次输入新密码"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <span class="dialog-footer">
          <el-button @click="handleLogout">取消 (退出登录)</el-button>
          <el-button type="primary" :loading="passwordLoading" @click="handleChangePassword">
            确认修改
          </el-button>
        </span>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/api'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import LoginGoldStream from './LoginGoldStream.vue'
import loginIndustrialWorkshop from '@/assets/login-industrial-workshop.jpg'
import { version as appVersion } from '../../package.json'

const buildDate = __BUILD_DATE__
const router = useRouter()
const loading = ref(false)
const form = reactive({
  username: '',
  password: ''
})

const handleLogin = async () => {
  if (!form.username || !form.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  
  loading.value = true
  try {
    const res = await api.post('auth/token/', form, {
      skipAuthExpiredHandler: true,
    })
    localStorage.setItem('token', res.access)
    
    // Check if password change is required
    if (res.must_change_password) {
      ElMessage.warning('为了您的账户安全，首次登录或重置后必须修改密码。')
      changePasswordVisible.value = true
      return
    }

    await fetchUserInfoAndRedirect()
  } catch (error) {
    console.error(error)
    ElMessage.error('登录失败，请检查用户名或密码')
  } finally {
    loading.value = false
  }
}

const fetchUserInfoAndRedirect = async () => {
  // Fetch user info to get role
  const userRes = await api.get('users/me/')
  
  localStorage.setItem('user_role', userRes.role)
  localStorage.setItem('user_id', userRes.id)
  localStorage.setItem('username', userRes.username)

  ElMessage.success('登录成功')
  router.push('/')
}

const changePasswordVisible = ref(false)
const passwordFormRef = ref(null)
const passwordLoading = ref(false)
const passwordForm = reactive({
  old_password: '',
  new_password: '',
  confirm_password: ''
})

const passwordRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '密码长度不能少于6位', trigger: 'blur' },
    { pattern: /^(?=.*[a-z])(?=.*[A-Z]).+$/, message: '密码必须包含大小写字母', trigger: 'blur' }
  ],
  confirm_password: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (rule, value, callback) => {
        if (value !== passwordForm.new_password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur'
    }
  ]
}

const handleChangePassword = async () => {
  if (!passwordFormRef.value) return
  
  await passwordFormRef.value.validate(async (valid) => {
    if (valid) {
      passwordLoading.value = true
      try {
        await api.post('users/change-password/', {
          old_password: passwordForm.old_password,
          new_password: passwordForm.new_password
        })
        
        ElMessage.success('密码修改成功，正在进入系统...')
        changePasswordVisible.value = false
        await fetchUserInfoAndRedirect()
      } catch (error) {
        const msg = error.response?.data?.detail || error.response?.data?.error || '修改密码失败'
        ElMessage.error(msg)
      } finally {
        passwordLoading.value = false
      }
    }
  })
}

const handleLogout = () => {
  changePasswordVisible.value = false
  localStorage.removeItem('token')
  localStorage.removeItem('user_role')
  localStorage.removeItem('user_id')
  localStorage.removeItem('username')
  ElMessage.info('已取消登录')
}
</script>

<style scoped>
.login-container {
  --gold: #f1cb87;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 40px;
  min-height: 100vh;
  min-height: 100svh;
  padding: 48px clamp(48px, 7.5vw, 208px) max(48px, 10vh);
  position: relative;
  overflow: hidden;
  isolation: isolate;
  background: #111315;
}
.login-container::after,
.login-container::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.login-container::after {
  z-index: -3;
  right: -26%;
  background: var(--login-cover) center / cover no-repeat;
  filter: grayscale(90%) sepia(38%);
}
.login-container::before {
  z-index: -2;
  background:
    linear-gradient(0deg, #090b0e 0%, rgba(9, 11, 14, .65) 18%, transparent 46%, rgba(10, 12, 15, .58)),
    linear-gradient(90deg, rgba(10, 13, 17, .97), rgba(14, 17, 21, .87) 32%, rgba(17, 18, 22, .38) 56%, rgba(8, 11, 16, .91)),
    radial-gradient(ellipse 20% 32% at 53% 62%, #ffae416b, transparent);
}
.login-intro {
  color: #fff7e8;
}
.eyebrow {
  display: flex;
  align-items: center;
  gap: 16px;
  margin: 0;
  color: var(--gold);
  font-size: clamp(11px, .85vw, 15px);
  font-weight: 600;
  letter-spacing: .21em;
}
.eyebrow span {
  width: 40px;
  height: 1px;
  background: currentColor;
}
.login-intro h1 {
  margin: 22px 0 18px;
  font-size: clamp(45px, 4.8vw, 98px);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: .055em;
  white-space: nowrap;
  --foil: linear-gradient(177deg, #ba781e 4%, #f6c666 15%, #fff8cf 30%, #ffdb88 43%,
    #d89636 52%, #f5be54 59%, #fff1ac 76%, #c88c34 91%, #f9ca73);
}
.gilded {
  width: fit-content;
  color: var(--gold);
}
@supports (background-clip: text) or (-webkit-background-clip: text) {
  .login-intro h1 {
    -webkit-text-stroke: .5px #fff1b796;
    filter: drop-shadow(0 1px 0 #75401b) drop-shadow(0 4px 8px #0004);
  }
  .gilded {
    /* Only the reflection moves. The brushed texture and gold base stay in the glyphs. */
    background-image:
      linear-gradient(112deg, transparent 39%, #ffcc4766 43%, #fff1a3a1 46%, #fffef4 48.5%,
        #fffce9 49.6%, #ffe49763 51.5%, #fffadaac 53.5%, transparent 56%),
      repeating-linear-gradient(-45deg, #fff5c816, transparent 1px, #6f3c140d 2px, transparent 3px),
      var(--foil);
    background-size: 250% 100%, 100% 100%, 100% 100%;
    background-repeat: no-repeat;
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
    animation: gild 6s linear -1s infinite;
  }
}
@keyframes gild {
  from { background-position: 100% 0, 0 0, 0 0; }
  to { background-position: 0 0, 0 0, 0 0; }
}
.intro-copy {
  margin: 0;
  font-size: clamp(15px, 1.15vw, 20px);
  line-height: 1.8;
  letter-spacing: .05em;
  color: #e2ded5;
}
.automation-flow {
  display: flex;
  align-items: center;
  margin: clamp(36px, 3.4vw, 66px) 0 0;
  padding: 0;
  list-style: none;
  font-size: clamp(14px, 1.05vw, 18px);
  --foil: linear-gradient(#ffefbb, #eac376 60%, #ffe4ac);
}
.automation-flow li {
  display: flex;
  align-items: center;
  gap: .65em;
  white-space: nowrap;
}
.automation-flow svg {
  width: 1.85em;
  height: 1.85em;
  fill: none;
  stroke: var(--gold);
  stroke-width: 1.65;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.automation-flow li + li::before {
  content: '';
  width: clamp(24px, 3vw, 64px);
  height: 1px;
  margin: 0 .65em 0 1.3em;
  background: linear-gradient(90deg, #eec78342, #eec783aa, #eec78342);
}
.login-card {
  --foil: linear-gradient(174deg, #ffdf93 8%, #fff1c3 33%, #e3aa4d 55%, #ffe5a2 75%, #c7964c);
  --field-bg: #111214;
  --field-text: #fff5de;
  color-scheme: dark;
  width: min(100%, clamp(392px, 30vw, 456px));
  flex: none;
  border-radius: 18px;
  border: 1px solid transparent;
  background:
    linear-gradient(135deg, #302a20, #1b1b1b 38%, #161719 70%, #232019) padding-box,
    linear-gradient(112deg, transparent 41%, #fff1be 49%, #ffe09a80 53%, transparent 59%) 100% 0 / 250% 100% no-repeat border-box,
    linear-gradient(140deg, #dbb46b, #655030 40%, #55472e 62%, #c6954e) border-box;
  animation: rim 6s linear -1s infinite;
  box-shadow: 0 26px 72px #0008, inset 0 1px 14px #ffdd9006;
}
@keyframes rim {
  from { background-position: 0 0, 100% 0, 0 0; }
  to { background-position: 0 0, 0 0, 0 0; }
}
.login-card :deep(.el-card__body) {
  padding: clamp(30px, 3vw, 48px) clamp(32px, 2.8vw, 44px) 30px;
}
.brand {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 16px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: .08em;
}
.logo-img {
  height: 50px;
  aspect-ratio: 69 / 76;
  background: linear-gradient(135deg, #e6ac51 12%, #ffefba 42%, #d49c41 70%, #ffdf9b);
  mask: url('@/assets/vue.svg') center / contain no-repeat;
}
.brand-name {
  padding-left: 16px;
  border-left: 1px solid #a1804c;
  white-space: nowrap;
}
.login-card h2 {
  margin: 34px 0 22px;
  font-size: 24px;
  line-height: 1.4;
  letter-spacing: .06em;
}
.login-card :deep(.el-form-item) {
  margin-bottom: 18px;
}
.login-card :deep(.el-input) {
  --el-input-bg-color: var(--field-bg);
  --el-input-text-color: var(--field-text);
  --el-input-placeholder-color: #ada99f;
  --el-input-icon-color: #cbb185;
  --el-input-border-color: #736142;
  --el-input-hover-border-color: #ba995b;
  --el-input-focus-border-color: var(--gold);
}
.login-card :deep(.el-input__wrapper) {
  min-height: 48px;
  border-radius: 8px;
}
.login-card :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px var(--gold) inset, 0 0 0 3px #ebb95322;
}
.login-card :deep(.el-input__inner) {
  caret-color: var(--gold);
}
.login-card :deep(.el-input__inner:-webkit-autofill),
.login-card :deep(.el-input__inner:autofill) {
  -webkit-text-fill-color: var(--field-text);
  box-shadow: 0 0 0 1000px var(--field-bg) inset;
}
.login-card :deep(.el-input__password:hover) {
  color: var(--gold);
}
.login-card :deep(.el-button--primary) {
  width: 100%;
  height: 48px;
  margin-top: 6px;
  border-radius: 8px;
  border: 1px solid #f0c984;
  background-image:
    linear-gradient(112deg, transparent 39%, #ffe49875 44%, #fff5cfde 48%, #fff9df 49%,
      #ffedac6b 51%, #fff4c891 53%, transparent 58%),
    repeating-linear-gradient(-45deg, #fff6c516, transparent 1px, #8e56140a 2px, transparent 3px),
    linear-gradient(112deg, #cc9138, #ebbb67 23%, #ffdf94 48%, #e7b764 78%, #d59c42);
  background-size: 250% 100%, 100% 100%, 100% 100%;
  background-repeat: no-repeat;
  animation: gild 6s linear -.55s infinite;
  color: #281b09;
  box-shadow: inset 0 1px 0 #fff3be80, 0 5px 20px #dfac481f;
  font-size: 16px;
  font-weight: 700;
  letter-spacing: .15em;
}
.login-card :deep(.el-button--primary.is-loading) {
  animation-play-state: paused;
}
.login-card :deep(.el-button--primary:hover) {
  filter: brightness(1.08);
}
.login-card :deep(.el-button--primary:focus-visible) {
  outline: 2px solid var(--gold);
  outline-offset: 3px;
}
.login-footer {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 30px;
  text-align: center;
  font-size: 12px;
  color: #b7ad9e;
}
.login-release {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 4px 12px;
}
.login-version {
  letter-spacing: .04em;
}
@media (min-width: 961px) and (max-width: 1150px) {
  .login-container {
    padding-inline: 5vw;
  }
  .automation-flow li + li::before {
    width: 22px;
    margin: 0 .15em 0 .8em;
  }
}
@media (max-width: 960px) {
  .login-container {
    flex-direction: column;
    justify-content: center;
    padding: 32px 20px max(40px, 8vh);
    gap: 30px;
  }
  .login-container::after {
    right: 0;
  }
  .login-container::before {
    background: linear-gradient(#101318e0, #1714109c, #0a0c0ff2);
  }
  .eyebrow,
  .intro-copy {
    display: none;
  }
  .login-intro h1 {
    font-size: clamp(28px, 9.8vw, 48px);
    margin: 0 auto;
  }
  .automation-flow {
    margin: 12px auto 0;
    justify-content: center;
    font-size: 13px;
  }
  .automation-flow svg {
    display: none;
  }
  .automation-flow li + li::before {
    width: 16px;
    background: #eec783aa;
    margin: 0 .2em 0 .85em;
  }
}
@media (max-width: 520px), (max-height: 680px) {
  .login-container {
    padding-block: 20px max(26px, 6vh);
    gap: 22px;
  }
  .login-card :deep(.el-card__body) {
    padding: 28px 24px 24px;
  }
  .brand {
    gap: 10px;
    font-size: clamp(15px, 4.8vw, 18px);
    letter-spacing: .04em;
  }
  .brand-name {
    padding-left: 10px;
  }
  .logo-img {
    height: 42px;
  }
  .login-card h2 {
    font-size: 21px;
    margin: 24px 0 16px;
  }
  .login-footer {
    margin-top: 22px;
  }
}
@media (prefers-reduced-motion: reduce), (forced-colors: active) {
  .login-card,
  .login-card :deep(.el-button--primary) {
    animation: none;
  }
  .gilded {
    animation: none;
    background-position: 48% 0, 0 0, 0 0;
  }
}
@media (forced-colors: active) {
  .login-card {
    border-color: CanvasText;
  }
  .logo-img {
    forced-color-adjust: none;
    background: CanvasText;
  }
  .login-container .gilded {
    color: CanvasText;
    background: none;
    filter: none;
    -webkit-text-stroke: 0;
    animation: none;
  }
}
</style>
