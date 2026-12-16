import { execFileSync } from 'node:child_process';

export function readCatalog<T>(sql: string, ...parameters: string[]): T[] {
  const read = `
import json, sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).as_uri() + "?mode=ro", uri=True) as db:
    db.row_factory = sqlite3.Row
    print(json.dumps([dict(row) for row in db.execute(sys.argv[2], sys.argv[3:])]))
`;
  const output = execFileSync(process.env.VISIONSTUDIO_PYTHON!, [
    '-c', read, process.env.VISION_QA_DB!, sql, ...parameters,
  ], { encoding: 'utf8' });
  return JSON.parse(output);
}
