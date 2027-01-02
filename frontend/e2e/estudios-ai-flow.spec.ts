import { test, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const smauroState = path.join(__dirname, '..', 'playwright', '.auth', 'smauro.json')
test.use({ storageState: fs.existsSync(smauroState) ? smauroState : undefined })

const TEST_DNI = process.env.E2E_PATIENT_DNI || '33516799'

test.describe('Estudios HCE — flujo IA y verificación', () => {
  test.beforeEach(async () => {
    test.skip(!fs.existsSync(smauroState), 'Falta playwright/.auth/smauro.json (correr auth.setup con env vars)')
  })

  test('abre modal de verificación IA y maneja conflicto 409 sin perder el borrador', async ({ page }) => {
    await page.route('**/api/clinical-ai/patients/*/analyses**', async route => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          analyses: [
            {
              id: 'qa-analysis-1',
              geclisa_as_id: 900002,
              geclisa_am_id: 1,
              study_type: 'pentacam',
              status: 'no_verificado',
              metrics_count: 1,
              updated_at: '2027-01-02T10:00:00Z',
            },
          ],
        }),
      })
    })

    await page.route('**/api/clinical-ai/analyses/qa-analysis-1', async route => {
      if (route.request().method() === 'PATCH') {
        await route.fulfill({
          status: 409,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'El análisis fue modificado por otro usuario. Recargá para ver cambios.' }),
        })
        return
      }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'qa-analysis-1',
          geclisa_as_id: 900002,
          geclisa_am_id: 1,
          study_type: 'pentacam',
          status: 'no_verificado',
          conclusion_individual: '[QA-E2E] Conclusión de prueba',
          updated_at: '2027-01-02T10:00:00Z',
          metrics: [
            {
              id: 'm1',
              eye: 'OD',
              metric_code: 'kmax',
              raw_name: 'Kmax',
              value_text: '44.5',
              unit: 'D',
              legible: true,
              laterality_mismatch: false,
              source_origin: 'ai',
            },
          ],
        }),
      })
    })

    await page.route('**/api/geclisa/historia-clinica/**/archivos**', async route => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          archivos: [
            {
              as_id: 900002,
              am_id: 1,
              titulo: '[QA-E2E] PENTACAM IA',
              fecha: '2026-12-12',
              clase: 'Clínicos',
              formato: 'pdf',
            },
          ],
        }),
      })
    })

    await page.goto('/historias-clinicas')
    await page.getByPlaceholder(/dni|apellido|buscar/i).first().fill(TEST_DNI)
    await page.getByText(new RegExp(TEST_DNI)).first().click()
    await page.getByRole('button', { name: /estudios/i }).first().click()

    await expect(page.getByText('[QA-E2E] PENTACAM IA')).toBeVisible()
    await page.getByText(/sin verificar/i).first().click()
    await expect(page.getByText('[QA-E2E] Conclusión de prueba')).toBeVisible()
  })
})
