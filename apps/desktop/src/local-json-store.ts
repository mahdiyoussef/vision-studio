import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

const MAX_BYTES = 8 * 1024 * 1024;

export class LocalJsonStore {
  private pending: Promise<unknown> = Promise.resolve();

  constructor(
    private readonly directory: string,
    private readonly keyPattern: RegExp,
    private readonly maxBytes = MAX_BYTES,
  ) {}

  private path(key: string): string {
    if (typeof key !== 'string' || !this.keyPattern.test(key)) {
      throw new Error('Invalid local storage key.');
    }
    return join(this.directory, `${key.toLowerCase()}.json`);
  }

  private enqueue<T>(operation: () => Promise<T>): Promise<T> {
    const result = this.pending.then(operation);
    this.pending = result.catch(() => {});
    return result;
  }

  read(key: string): Promise<string | null> {
    const path = this.path(key);
    return this.enqueue(async () => {
      try {
        return await readFile(path, 'utf8');
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null;
        throw error;
      }
    });
  }

  write(key: string, value: string | null): Promise<void> {
    const path = this.path(key);
    if (value !== null && (typeof value !== 'string' || Buffer.byteLength(value) > this.maxBytes)) {
      throw new Error('Document exceeds the local storage limit.');
    }
    return this.enqueue(async () => {
      if (value === null) {
        await rm(path, { force: true });
        return;
      }
      await mkdir(this.directory, { recursive: true, mode: 0o700 });
      const temporary = `${path}.tmp`;
      await writeFile(temporary, value, { mode: 0o600 });
      await rename(temporary, path);
    });
  }

  async flush(): Promise<void> {
    await this.pending;
  }
}
