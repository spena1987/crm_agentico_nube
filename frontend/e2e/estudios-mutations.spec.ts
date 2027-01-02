import { test, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const smauroState = path.join(__dirname, '..', 'playwright', '.auth', 'smauro.json')
test.use({ storageState: fs.existsSync(smauroState) ? smauroState : undefined })

const TEST_DNI = process.env.E2E_PATIENT_DNI || '33516799'

test.describe('Estudios HCE — etiquetas ordenadas, título libre y modal de borrado', () => {
  test.beforeEach(async () => {
    test.skip(!fs.existsSync(smauroState), 'Falta playwright/.auth/smauro.json (correr auth.setup con env vars)')
  })

  test('muestra etiquetas de /config ordenadas A-Z y permite título personalizado con contador /45', async ({
    page,
  }) => {
    await page.route('**/api/estudios-tecnicos/config', async route => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          presets: [
            { id: '1', nombre: 'Topografía', activo: true },
            { id: '2', nombre: 'Biometría', activo: true },
            { id: '3', nombre: 'Inactivo', activo: false },
            { id: '4', nombre: 'OCT Macular', activo: true },
          ],
        }),
      })
    })

    await page.goto('/historias-clinicas')
    await page.getByPlaceholder(/dni|apellido|buscar/i).first().fill(TEST_DNI)
    await page.getByText(new RegExp(TEST_DNI)).first().click()
    await page.getByRole('button', { name: /estudios/i }).first().click()

    await page.getByRole('button', { name: /nuevo estudio/i }).click()
    const tipoSelect = page.locator('select').first()
    const options = await tipoSelect.locator('option').allTextContents()

    expect(options).toEqual([
      'Seleccione estudio...',
      'Biometría',
      'OCT Macular',
      'Topografía',
      'Otro (escribir título personalizado)...',
    ])

    await tipoSelect.selectOption('__CUSTOM__')
    const customInput = page.getByPlaceholder(/escribí el título del estudio/i)
    await customInput.fill('[QA-E2E] Estudio Custom')
    await expect(page.getByText(/\/45 geclisa/i)).toBeVisible()
  })
})
