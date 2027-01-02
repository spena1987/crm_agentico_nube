import { test as setup, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const authDir = path.join(__dirname, '..', 'playwright', '.auth')

async function loginAndSave(
  page: import('@playwright/test').Page,
  email: string | undefined,
  password: string | undefined,
  fileName: string
) {
  fs.mkdirSync(authDir, { recursive: true })
  const outPath = path.join(authDir, fileName)

  if (!email || !password) {
    setup.skip(true, `Definí las variables de entorno para generar ${fileName}`)
    return
  }

  await page.goto('/login')
  await page.getByLabel(/correo|email|usuario/i).first().fill(email)
  await page.getByLabel(/contrase|password/i).first().fill(password)
  await page.getByRole('button', { name: /ingresar|iniciar|entrar/i }).click()
  await expect(page).not.toHaveURL(/\/login/i, { timeout: 15000 })
  await page.context().storageState({ path: outPath })
}

setup('authenticate as smauro', async ({ page }) => {
  await loginAndSave(
    page,
    process.env.E2E_SMAURO_EMAIL,
    process.env.E2E_SMAURO_PASSWORD,
    'smauro.json'
  )
})

setup('authenticate as admin', async ({ page }) => {
  await loginAndSave(
    page,
    process.env.E2E_ADMIN_EMAIL,
    process.env.E2E_ADMIN_PASSWORD,
    'admin.json'
  )
})
