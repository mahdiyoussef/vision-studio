import { test, expect, type APIRequestContext } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { readFileSync, existsSync } from 'node:fs';
import { readCatalog } from './catalog';

async function createProject(request: APIRequestContext, name: string) {
  const response = await request.post('/api/projects', {
    data: { name, task_type: 'detection', classes: [{ name: 'Region' }] },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

test('project lifecycle, validation, unique name, and error envelope match SQLite', async ({ request }) => {
  const name = `QA café • ${randomUUID()}`;
  const invalid = await request.post('/api/projects', {
    data: { name: 'x'.repeat(256), task_type: 'detection', classes: [] },
  });
  expect(invalid.status()).toBe(422);
  expect(await invalid.json()).toMatchObject({ error: { code: 'validation_failed', request_id: expect.any(String) } });
  const project = await createProject(request, name);
  try {
    const duplicate = await request.post('/api/projects', {
      data: { name, task_type: 'detection', classes: [{ name: 'Region' }] },
    });
    expect(duplicate.status()).toBe(400);

    const detail = await request.get(`/api/projects/${project.id}`);
    expect(await detail.json()).toMatchObject({ id: project.id, name, media_count: 0 });
    const updated = await request.patch(`/api/projects/${project.id}`, { data: { name: `${name} updated` } });
    await expect(updated).toBeOK();
    expect(readCatalog('SELECT name FROM projects WHERE id = ?', project.id)).toEqual([{ name: `${name} updated` }]);
  } finally {
    expect((await request.delete(`/api/projects/${project.id}`)).status()).toBe(204);
  }
  expect((await request.get(`/api/projects/${project.id}`)).status()).toBe(404);
  expect(readCatalog('SELECT id FROM project_classes WHERE project_id = ?', project.id)).toEqual([]);
});

test('concurrent duplicate submissions leave exactly one project', async ({ request }) => {
  const name = `Concurrent QA ${randomUUID()}`;
  const data = { name, task_type: 'detection', classes: [{ name: 'Region' }] };
  const results = await Promise.all([request.post('/api/projects', { data }), request.post('/api/projects', { data })]);
  const rows = readCatalog<{ id: string }>('SELECT id FROM projects WHERE name = ?', name);
  try {
    expect(rows).toHaveLength(1);
    expect(results.map((response) => response.status()).filter((status) => status === 201)).toHaveLength(1);
    for (const response of results) expect([201, 400, 409]).toContain(response.status());
  } finally {
    for (const row of rows) await request.delete(`/api/projects/${row.id}`);
  }
});

test('project deletion removes both media rows and uploaded files', async ({ request }) => {
  const project = await createProject(request, `File cleanup QA ${randomUUID()}`);
  let paths: string[] = [];
  try {
    const upload = await request.post(`/api/projects/${project.id}/media`, {
      multipart: {
        files: {
          name: 'practice-shapes.png', mimeType: 'image/png',
          buffer: readFileSync('apps/frontend/public/recipes/practice-shapes.png'),
        },
      },
    });
    await expect(upload).toBeOK();
    const result = await upload.json();
    expect(result.uploaded_count).toBe(1);
    const [media] = result.media_assets;
    paths = [media.file_path, media.thumbnail_path];
    expect(paths.every((path) => existsSync(path))).toBe(true);
    expect((await request.delete(`/api/projects/${project.id}`)).status()).toBe(204);
    expect((await request.get(`/api/media/${media.id}/file`)).status()).toBe(404);
    expect(readCatalog('SELECT id FROM media_assets WHERE project_id = ?', project.id)).toEqual([]);
    expect(paths.map((path) => existsSync(path)), 'Original and thumbnail must be removed').toEqual([false, false]);
  } finally {
    await request.delete(`/api/projects/${project.id}`);
  }
});
