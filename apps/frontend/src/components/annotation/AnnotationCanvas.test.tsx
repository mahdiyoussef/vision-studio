import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { AnnotationCanvas } from './AnnotationCanvas';

// Mock react-konva to render DOM elements in jsdom environment
vi.mock('react-konva', async () => {
  const { forwardRef } = await vi.importActual<typeof import('react')>('react');
  return {
  Stage: forwardRef<HTMLDivElement, { children: React.ReactNode; 'data-testid'?: string }>(
    ({ children, 'data-testid': testId }, ref) => <div ref={ref} data-testid={testId || 'stage'}>{children}</div>,
  ),
  Layer: ({ children }: any) => <div>{children}</div>,
  Group: ({ children }: any) => <div>{children}</div>,
  Rect: ({ id, onClick }: any) => <div data-testid="konva-rect" id={id} onClick={onClick} />,
  Circle: (props: any) => <div data-testid="konva-circle" {...props} />,
  Line: (props: any) => <div data-testid="konva-line" {...props} />,
  Image: (props: any) => <div data-testid="konva-image" {...props} />,
  };
});

// Mock useEffect to avoid infinite loops in tests
vi.mock('react', async () => {
  const actual: any = await vi.importActual('react');
  return {
    ...actual,
    useEffect: (effect: any) => {
      if (typeof effect === 'function') {
        return () => {
          // Cleanup function
        };
      }
      return undefined;
    },
  };
});

describe('AnnotationCanvas', () => {
  const dummyClasses = [{ id: 'cls-1', project_id: 'p-1', name: 'car', color: '#FF0000' }];

  it('renders stage and annotations correctly', () => {
    const handleAnnotationsChange = vi.fn();

    render(
      <AnnotationCanvas
        imageUrl="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        classes={dummyClasses}
        activeClassId="cls-1"
        activeTool="box"
        annotations={[
          {
            id: 'box-1',
            project_class_id: 'cls-1',
            annotation_type: 'box',
            coordinates: { x: 10, y: 20, w: 100, h: 80 },
            bbox: { x: 10, y: 20, w: 100, h: 80 },
            area: 8000,
          },
        ]}
        onAnnotationsChange={handleAnnotationsChange}
      />
    );

    expect(screen.getByTestId('konva-stage')).toBeInTheDocument();
    expect(screen.getByTestId('konva-rect')).toBeInTheDocument();
  });
});
