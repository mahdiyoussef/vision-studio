import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

const fixture = fileURLToPath(new URL('./tests/cvat-fixture.ts', import.meta.url));
export default defineConfig({
    test: {
        environment: 'jsdom',
        include: ['infra/cvat/keyboard/**/*.test.tsx'],
        alias: Object.fromEntries([
            'actions/annotation-actions', 'cvat-canvas-wrapper', 'cvat-core-wrapper',
            'cvat-store', 'utils/is-able-to-change-frame', 'react-redux',
        ].map((name) => [name, fixture])),
    },
});
