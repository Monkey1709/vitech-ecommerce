import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import PurchaseVariantPicker from './PurchaseVariantPicker.jsx'

const options = [
  { value: 'v1', name: 'Điện thoại', sku: 'PHONE-DEN', label: 'Điện thoại / Đen / PHONE-DEN' },
  { value: 'v2', name: 'Điện thoại', sku: 'PHONE-TRANG', label: 'Điện thoại / Trắng / PHONE-TRANG' },
]
function setup(props = {}) {
  const changed = vi.fn()
  function Form() {
    const [value, setValue] = useState(props.value ?? '')
    return <><PurchaseVariantPicker label="Sản phẩm" options={options} {...props} value={value} className="picker"
      onChange={(id, text) => { setValue(id); changed(id, text) }} /><button type="button">Bên ngoài</button></>
  }
  render(<Form />)
  return { input: screen.getByRole('combobox', { name: 'Sản phẩm' }), changed, user: userEvent.setup() }
}

test('arrow menu selects a variant and displays its full name, color and SKU', async () => {
  const { input, changed, user } = setup()
  await user.click(screen.getByRole('button', { name: 'Mở danh sách sản phẩm' }))
  expect(screen.getAllByRole('option')).toHaveLength(2)
  await user.click(screen.getByRole('option', { name: options[1].label }))
  expect(input).toHaveValue(options[1].label)
  expect(changed).toHaveBeenLastCalledWith('v2', options[1].label)
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
})

test('unaccented name and color filter the menu and Enter chooses the matching variant', async () => {
  const { input, changed, user } = setup()
  await user.type(input, 'dien thoai trang')
  expect(screen.getAllByRole('option')).toHaveLength(1)
  expect(screen.getByRole('option')).toHaveTextContent('PHONE-TRANG')
  await user.keyboard('{Enter}')
  expect(input).toHaveValue(options[1].label)
  expect(changed).toHaveBeenLastCalledWith('v2', options[1].label)
})

test('an exact SKU can be typed directly and normalizes to its label on blur', async () => {
  const { input, changed, user } = setup()
  await user.type(input, 'phone-den')
  expect(changed).toHaveBeenLastCalledWith('v1', 'phone-den')
  await user.click(screen.getByRole('button', { name: 'Bên ngoài' }))
  expect(input).toHaveValue(options[0].label)
  expect(input).toHaveAttribute('aria-expanded', 'false')
})

test('editing a selected label clears its old ID and retains unknown text for correction', async () => {
  const { input, changed, user } = setup({ value: 'v1' })
  await user.clear(input)
  await user.type(input, 'Mã chưa có')
  expect(changed).toHaveBeenLastCalledWith('', 'Mã chưa có')
  expect(screen.getByRole('status')).toHaveTextContent('Không tìm thấy sản phẩm phù hợp')
  await user.click(screen.getByRole('button', { name: 'Bên ngoài' }))
  expect(input).toHaveValue('Mã chưa có')
})

test('keyboard navigation skips choices already used and cannot select their SKU', async () => {
  const { input, changed, user } = setup({ options: [{ ...options[0], disabled: true }, options[1]] })
  await user.click(screen.getByRole('button', { name: 'Mở danh sách sản phẩm' }))
  expect(screen.getByRole('option', { name: options[0].label })).toBeDisabled()
  await user.keyboard('{ArrowDown}{Enter}')
  expect(changed).toHaveBeenLastCalledWith('v2', options[1].label)
  await user.clear(input)
  await user.type(input, 'PHONE-DEN')
  expect(changed).toHaveBeenLastCalledWith('', 'PHONE-DEN')
  await user.keyboard('{Enter}')
  expect(changed).toHaveBeenLastCalledWith('', 'PHONE-DEN')
})

test('Escape closes the menu and ArrowDown opens it again', async () => {
  const { input, user } = setup()
  await user.click(input)
  await user.keyboard('{Escape}')
  expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  fireEvent.keyDown(input, { key: 'ArrowDown' })
  expect(screen.getByRole('listbox')).toBeInTheDocument()
  fireEvent.resize(window)
  expect(screen.getByRole('listbox')).toBeInTheDocument()
})
