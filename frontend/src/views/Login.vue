<template>
  <div
    class="login-container"
    :style="{ '--login-cover': `url(${loginIndustrialWorkshop})` }"
  >
    <section class="login-intro" aria-label="生产现场">
      <p class="eyebrow">TEST CASE MANAGEMENT</p>
      <h1>让每一次测试<br><strong>都有迹可循</strong></h1>
      <p class="intro-copy">从需求到交付，沉淀清晰、可靠、可追溯的质量资产。</p>
      <div class="scene-caption">
        <span class="scene-caption-dot"></span>
        生产现场 · 品质先行
      </div>
    </section>

    <el-card class="login-card">
      <div class="login-header">
        <div class="logo-wrapper">
          <img src="@/assets/vue.svg" alt="AOTAI" class="logo-img" />
        </div>
        <h2>山东奥太测试用例管理系统</h2>
        <p>欢迎登录，请使用您的账号继续</p>
      </div>
      <el-form :model="form" @submit.prevent="handleLogin" size="large">
        <el-form-item>
          <el-input 
            v-model="form.username" 
            placeholder="用户名" 
            prefix-icon="User"
          />
        </el-form-item>
        <el-form-item>
          <el-input 
            v-model="form.password" 
            type="password" 
            placeholder="密码" 
            prefix-icon="Lock"
            show-password
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading" style="width: 100%">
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
      width="400px"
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
  display: flex;
  justify-content: space-between;
  align-items: center;
  min-height: 100vh;
  box-sizing: border-box;
  padding: clamp(32px, 7vw, 112px);
  overflow: hidden;
  position: relative;
  isolation: isolate;
  background: var(--login-cover) center / cover no-repeat;
}
.login-container::before {
  content: '';
  position: absolute;
  z-index: -1;
  inset: 0;
  background:
    linear-gradient(90deg, rgba(7, 21, 37, 0.92) 0%, rgba(10, 30, 50, 0.84) 36%, rgba(8, 25, 42, 0.45) 62%, rgba(6, 17, 29, 0.72) 100%),
    linear-gradient(0deg, rgba(7, 19, 33, 0.32), rgba(7, 19, 33, 0.32));
}
.login-container::after {
  content: '';
  position: absolute;
  z-index: -1;
  width: min(48vw, 680px);
  height: min(48vw, 680px);
  top: -32%;
  left: 18%;
  border: 1px solid rgba(160, 216, 255, 0.22);
  border-radius: 50%;
  box-shadow: 0 0 0 44px rgba(160, 216, 255, 0.035), 0 0 0 112px rgba(160, 216, 255, 0.025);
}
.login-intro {
  max-width: 550px;
  color: #fff;
  animation: enter-left 600ms ease-out both;
}
.eyebrow {
  margin: 0;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.18em;
}
.eyebrow {
  color: #91d7ff;
}
.login-intro h1 {
  margin: 22px 0 20px;
  font-size: clamp(40px, 4vw, 64px);
  font-weight: 400;
  line-height: 1.22;
  letter-spacing: 0.03em;
}
.login-intro h1 strong {
  color: #75caff;
  font-weight: 700;
}
.intro-copy {
  max-width: 410px;
  margin: 0;
  color: rgba(235, 246, 255, 0.76);
  font-size: 16px;
  line-height: 1.8;
}
.scene-caption {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 56px;
  color: rgba(232, 245, 255, 0.68);
  font-size: 13px;
  letter-spacing: 0.08em;
}
.scene-caption-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #75caff;
  box-shadow: 0 0 0 6px rgba(117, 202, 255, 0.16);
}
.login-card {
  width: min(100%, 450px);
  flex: 0 0 auto;
  border: 1px solid rgba(255, 255, 255, 0.7);
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 28px 80px rgba(2, 12, 24, 0.38);
  animation: enter-right 600ms 100ms ease-out both;
}
.login-card :deep(.el-card__body) {
  padding: 44px 42px 34px;
}
.login-header {
  text-align: center;
  margin-bottom: 34px;
}
.logo-wrapper {
  display: flex;
  justify-content: center;
  margin-bottom: 12px;
}
.logo-img {
  width: auto;
  height: 58px;
}
.login-header h2 {
  margin: 10px 0 10px;
  color: #17283a;
  font-size: 26px;
  font-weight: 700;
  letter-spacing: 0.04em;
}
.login-header p {
  color: #7e8b98;
  font-size: 14px;
  margin: 0;
}
.login-card :deep(.el-form-item) {
  margin-bottom: 20px;
}
.login-card :deep(.el-input__wrapper) {
  min-height: 42px;
  border-radius: 8px;
  box-shadow: 0 0 0 1px #dce5ed inset;
}
.login-card :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #258ad0 inset, 0 0 0 3px rgba(37, 138, 208, 0.12);
}
.login-card :deep(.el-button--primary) {
  height: 44px;
  border-radius: 8px;
  border: 0;
  background: linear-gradient(100deg, #147ac2, #38a5e8);
  box-shadow: 0 10px 20px rgba(20, 122, 194, 0.22);
  font-size: 15px;
  font-weight: 600;
}
.login-card :deep(.el-button--primary:hover) {
  background: linear-gradient(100deg, #0f6eae, #2898dc);
}
.login-footer {
  display: flex;
  flex-direction: column;
  gap: 6px;
  text-align: center;
  margin-top: 28px;
  font-size: 12px;
  color: #a2adba;
}
.login-release {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 4px 12px;
  color: #7f8d9b;
}
.login-version {
  letter-spacing: 0.04em;
}
@keyframes enter-left {
  from {
    opacity: 0;
    transform: translateX(-18px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}
@keyframes enter-right {
  from {
    opacity: 0;
    transform: translateX(18px);
  }
  to {
    opacity: 1;
    transform: translateX(0);
  }
}
@media (max-width: 880px) {
  .login-container {
    justify-content: center;
    padding: 28px;
  }
  .login-intro {
    display: none;
  }
}
@media (max-width: 520px) {
  .login-container {
    padding: 18px;
  }
  .login-card :deep(.el-card__body) {
    padding: 36px 26px 28px;
  }
  .login-header h2 {
    font-size: 22px;
  }
}
</style>
