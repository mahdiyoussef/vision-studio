import React, { useState } from 'react';
import { TransformStep } from '@/features/augmentation/api/augmentationApi';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { Plus, Search } from 'lucide-react';

interface CatalogTransform {
  name: string;
  category: 'Spatial' | 'Color' | 'Blur & Noise';
  description: string;
  defaultParams: Record<string, any>;
}

const CATALOG: CatalogTransform[] = [
  {
    name: 'HorizontalFlip',
    category: 'Spatial',
    description: 'Flip image horizontally across vertical axis',
    defaultParams: { p: 0.5 },
  },
  {
    name: 'VerticalFlip',
    category: 'Spatial',
    description: 'Flip image vertically across horizontal axis',
    defaultParams: { p: 0.5 },
  },
  {
    name: 'RandomRotate90',
    category: 'Spatial',
    description: 'Randomly rotate image by 90 degrees 0 to 3 times',
    defaultParams: { p: 0.5 },
  },
  {
    name: 'RandomBrightnessContrast',
    category: 'Color',
    description: 'Randomly adjust brightness and contrast',
    defaultParams: { p: 0.5, brightness_limit: 0.2, contrast_limit: 0.2 },
  },
  {
    name: 'CLAHE',
    category: 'Color',
    description: 'Contrast Limited Adaptive Histogram Equalization',
    defaultParams: { p: 0.5, clip_limit: 4.0 },
  },
  {
    name: 'Blur',
    category: 'Blur & Noise',
    description: 'Blur the image using a random kernel size',
    defaultParams: { p: 0.5, blur_limit: 7 },
  },
  {
    name: 'GaussNoise',
    category: 'Blur & Noise',
    description: 'Apply Gaussian noise to the input image',
    defaultParams: { p: 0.5 },
  },
];

interface TransformCatalogProps {
  onAddTransform: (transform: TransformStep) => void;
}

export const TransformCatalog: React.FC<TransformCatalogProps> = ({ onAddTransform }) => {
  const [search, setSearch] = useState('');

  const filteredCatalog = CATALOG.filter(
    (item) =>
      item.name.toLowerCase().includes(search.toLowerCase()) ||
      item.description.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-3">
      <div className="relative">
        <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
        <Input
          aria-label="Search transforms"
          placeholder="Search transforms"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="pl-8 h-8 text-xs bg-slate-900 border-slate-800 text-slate-200"
        />
      </div>

      <div className="catalog-rows space-y-2 overflow-y-auto pr-1">
        {filteredCatalog.map((item) => (
          <div
            key={item.name}
            data-testid={`catalog-item-${item.name}`}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 rounded-lg border border-slate-800 p-3 transition-colors hover:border-slate-700"
          >
            <div className="min-w-0">
              <p title={item.name} className="truncate text-xs font-medium text-slate-200">{item.name}</p>
              <p className="mt-1 text-[11px] leading-snug text-slate-400">{item.category} · {item.description}</p>
            </div>

            <Button
              size="sm"
              variant="outline"
              aria-label={`Add ${item.name}`}
              data-testid={`btn-add-transform-${item.name}`}
              onClick={() => onAddTransform({ name: item.name, params: { ...item.defaultParams } })}
              className="px-2"
            >
              <Plus size={13} aria-hidden="true" /> Add
            </Button>
          </div>
        ))}
        {!filteredCatalog.length && <p className="text-xs text-slate-400">No matching transforms</p>}
      </div>
    </div>
  );
};
