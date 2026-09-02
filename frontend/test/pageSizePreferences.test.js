import assert from 'node:assert/strict'
import test from 'node:test'

import {
  getPageSizePreference,
  setPageSizePreference,
} from '../src/composables/pageSizePreferences.js'

const createStorage = () => {
  const values = new Map()
  return {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
  }
}

test('restores a saved page size when a list is opened again', () => {
  const storage = createStorage()
  const pageSizes = [10, 20, 50, 100]

  setPageSizePreference(storage, 'users', 50)

  assert.equal(getPageSizePreference(storage, 'users', pageSizes, 20), 50)
})

test('falls back to the default when the saved page size is not available', () => {
  const storage = createStorage()
  const pageSizes = [10, 20, 50, 100]

  setPageSizePreference(storage, 'users', 500)

  assert.equal(getPageSizePreference(storage, 'users', pageSizes, 20), 20)
})
