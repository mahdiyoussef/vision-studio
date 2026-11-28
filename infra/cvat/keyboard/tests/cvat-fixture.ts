// Test double for the pinned CVAT contracts. These tests do not replace an upstream build.
import { vi } from 'vitest';

export enum CanvasMode { IDLE = 'idle', DRAW = 'draw' }
export enum ObjectType { SHAPE = 'shape', TRACK = 'track' }
export enum ShapeType { RECTANGLE = 'rectangle', POLYGON = 'polygon' }
export type Label = { id: number; name: string; type: string };
export class Canvas {
    geometry = { image: { width: 100, height: 80 }, offset: 1000 };
    root = document.createElement('div');
    mode = vi.fn(() => CanvasMode.IDLE);
    html() { return this.root; }
}
export class Job {
    id = 1;
    stopFrame = 10;
    frames = { search: vi.fn(async (_filter: object, start: number, _stop: number): Promise<number | null> => start) };
}
export class ObjectState {
    clientID: number | null = null;
    frame = 0;
    objectType = ObjectType.SHAPE;
    shapeType = ShapeType.RECTANGLE;
    label: Label = { id: 1, name: 'Animal', type: 'any' };
    points: number[] | null = [];
    rotation: number | null = 0;
    lock = false;
    hidden = false;
    isGroundTruth = false;
    zOrder = 0;
    save = vi.fn(async () => this);
    constructor(values: Partial<ObjectState>) { Object.assign(this, values); }
}
export type CombinedState = {
    annotation: {
        canvas: { instance: Canvas | null; ready: boolean };
        player: { playing: boolean; frame: { number: number; fetching: boolean; data: { deleted: boolean } | null } };
        job: { instance: Job | null; saving: boolean; labels: Label[] };
        annotations: { states: ObjectState[]; zLayer: { cur: number }; history: { undo: unknown[] } };
    };
};
export let store: CombinedState;
export function reset() {
    store = { annotation: {
        canvas: { instance: new Canvas(), ready: true },
        player: { playing: false, frame: { number: 0, fetching: false, data: { deleted: false } } },
        job: { instance: new Job(), saving: false, labels: [{ id: 1, name: 'Animal', type: 'any' }] },
        annotations: { states: [], zLayer: { cur: 2 }, history: { undo: ['Created shape'] } },
    } };
}
export const getCVATStore = () => ({ getState: () => store });
export const getCore = () => ({ classes: { ObjectState } });
export type ThunkDispatch = <T>(action: () => T) => T;
export const dispatch = vi.fn<ThunkDispatch>((action) => action());
export const useDispatch = <T>() => dispatch as T;
export const useSelector = <T>(select: (state: CombinedState) => T) => select(store);
export const createAnnotationsAsync = vi.fn((_states: ObjectState[]) => async (): Promise<number[]> => [17]);
export const fetchAnnotationsAsync = vi.fn(() => async () => {});
export const saveAnnotationsAsync = vi.fn(() => async () => {});
export const undoActionAsync = vi.fn(() => async () => { store.annotation.annotations.history = { undo: [] }; });
export const changeFrameAsync = vi.fn((target: number) => async () => { store.annotation.player.frame.number = target; });
const isAbleToChangeFrame = vi.fn((_frame: number) => true);
export default isAbleToChangeFrame;
