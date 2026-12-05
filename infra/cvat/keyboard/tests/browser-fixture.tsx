import React, { useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import KeyboardAnnotation from '../keyboard-annotation';
import type { ShapeOption } from '../keyboard-annotation';

function Fixture() {
    const [frame, setFrame] = useState(0);
    const [shapes, setShapes] = useState<(ShapeOption & { frame: number })[]>([]);
    const [saved, setSaved] = useState<unknown>(null);
    const history = useRef<typeof shapes[]>([]);
    const sequence = useRef(0);
    const [events, setEvents] = useState<string[]>([]);
    return <>
        <KeyboardAnnotation
            key={frame}
            bounds={{ width: 100, height: 80 }}
            labels={[{ id: 1, name: 'Animal', type: 'any' }, { id: 2, name: 'Vehicle', type: 'any' }]}
            shapes={shapes.filter((shape) => shape.frame === frame)}
            focusCrosshair={frame > 0}
            commit={async (change) => {
                history.current.push(shapes);
                const id = change.id ?? ++sequence.current;
                setShapes([...shapes.filter((shape) => shape.id !== id), { ...change, id, frame }]);
            }}
            undo={async () => { const previous = history.current.pop(); if (previous) setShapes(previous); }}
            save={async () => {
                setSaved({ frame, shapes });
                setEvents((previous) => [...previous, `save ${frame}`]);
            }}
            next={async () => {
                setEvents((previous) => [...previous, `next ${frame + 1}`]);
                setFrame(frame + 1);
            }}
        />
        <output aria-label='Fixture shapes'>{JSON.stringify(shapes)}</output>
        <output aria-label='Fixture save'>{JSON.stringify(saved)}</output>
        <output aria-label='Fixture frame'>{frame}</output>
        <output aria-label='Fixture events'>{JSON.stringify(events)}</output>
    </>;
}

createRoot(document.getElementById('root')!).render(<Fixture />);
