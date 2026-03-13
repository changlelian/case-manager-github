<template>
  <div class="login-container">
    <el-card class="login-card">
      <div class="login-header">
        <div class="logo-wrapper">
          <img src="@/assets/vue.svg" alt="Logo" class="logo-img" />
        </div>
        <h2>山东奥太电气测试用例管理系统</h2>
        <p>欢迎登录</p>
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
        研发：焊研二十五部@连常乐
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
    const res = await api.post('auth/token/', form)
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
  justify-content: center;
  align-items: center;
  height: 100vh;
  background-color: #2d3a4b;
  background-image: url('https://gw.alipayobjects.com/zos/rmsportal/TVYTbAXWheQpRcWDaDMu.svg');
  background-repeat: no-repeat;
  background-position: center 110px;
  background-size: 100%;
}
.login-card {
  width: 480px;
  border-radius: 8px;
}
.login-header {
  text-align: center;
  margin-bottom: 30px;
}
.logo-wrapper {
  margin-bottom: 15px;
}
.logo-img {
  height: 60px;
  width: auto;
}
.login-header h2 {
  font-size: 24px;
  color: #333;
  margin-bottom: 10px;
  font-weight: 600;
}
.login-header p {
  font-size: 14px;
  color: #999;
  margin: 0;
}
.login-footer {
  text-align: center;
  margin-top: 20px;
  font-size: 12px;
  color: #909399;
}
</style>
