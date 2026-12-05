import { isAbsolute } from 'node:path';
import { stat } from 'node:fs/promises';
import { LocalJsonStore } from './local-json-store';

export function isTrainingDevice(value: unknown): value is string {
  return typeof value === 'string' && /^(auto|cpu|cuda:(0|[1-9][0-9]{0,2}))$/.test(value);
}

export class DesktopPreferences {
  private readonly store: LocalJsonStore;

  constructor(directory: string) {
    this.store = new LocalJsonStore(directory, /^(training-device|export-directory)$/, 4096);
  }

  async readDevice(): Promise<string> {
    const value = await this.store.read('training-device');
    if (value === null) return 'auto';
    const device: unknown = JSON.parse(value);
    if (!isTrainingDevice(device)) throw new Error('The saved training device is invalid.');
    return device;
  }

  writeDevice(device: unknown) {
    if (!isTrainingDevice(device)) throw new Error('Select a valid training device.');
    return this.store.write('training-device', JSON.stringify(device));
  }

  async readExportDirectory(): Promise<string | null> {
    const folder = await this.store.read('export-directory');
    return folder && isAbsolute(folder) && (await stat(folder).catch(() => null))?.isDirectory() ? folder : null;
  }

  async writeExportDirectory(directory: string | null) {
    if (directory !== null && (!isAbsolute(directory) || !(await stat(directory)).isDirectory())) {
      throw new Error('Select a folder for exports.');
    }
    await this.store.write('export-directory', directory);
  }

  flush() {
    return this.store.flush();
  }
}
