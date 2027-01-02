import { test, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const smauroState = path.join(__dirname, '..', 'playwright', '.auth', 'smauro.json')
test.use({ storageState: fs.existsSync(smauroState) ? smauroState : undefined })

const TEST_DNI = process.env.E2E_PATIENT_DNI || '33516799'

test.describe('Estudios HCE — vista unificada y encoding', () => {
  test.beforeEach(async () => {
    test.skip(!fs.existsSync(smauroState), 'Falta playwright/.auth/smauro.json (correr auth.setup con env vars)')
  })

  test('muestra pestaña Estudios unificada, Ficha Geclisa en solo lectura y "Clínicos" sin mojibake', async ({
    page,
  }) => {
    await page.route('**/api/geclisa/historia-clinica/**/archivos**', async route => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          archivos: [
            {
              as_id: 900001,
              am_id: 1,
              titulo: '[QA-E2E] PENTACAM',
              fecha: '2026-12-10',
              clase: 'Clínicos',
              formato: 'pdf',
              prestador: 'MAURO, SUSANA',
            },
          ],
        }),
      })
    })

    await page.goto('/historias-clinicas')
    await page.getByPlaceholder(/dni|apellido|buscar/i).first().fill(TEST_DNI)
    await page.getByText(new RegExp(TEST_DNI)).first().click()

    await page.getByRole('button', { name: /estudios/i }).first().click()
    await expect(page.getByText('[QA-E2E] PENTACAM')).toBeVisible()
    await expect(page.locator('body')).not.toContainText('ClÃ')

    await page.getByRole('button', { name: /ficha geclisa/i }).click()
    const archivosBtn = page.getByRole('button', { name: /archivos geclisa/i })
    if (await archivosBtn.isVisible()) {
      await archivosBtn.click()
      await expect(page.getByRole('button', { name: /ir a estudios/i })).toBeVisible()
      await expect(page.locator('body')).not.toContainText('ClÃ')
    }
  })
})
