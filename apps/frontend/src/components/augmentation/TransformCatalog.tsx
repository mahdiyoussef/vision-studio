import React, { useState } from 'react';
import { TransformStep } from '@/api/augmentationApi';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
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
          placeholder="Search transforms..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="pl-8 h-8 text-xs bg-slate-900 border-slate-800 text-slate-200"
        />
      </div>

      <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
        {filteredCatalog.map((item) => (
          <div
            key={item.name}
            data-testid={`catalog-item-${item.name}`}
            className="p-3 bg-slate-900/60 border border-slate-800 hover:border-slate-700 rounded-lg flex items-center justify-between transition-all"
          >
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold text-slate-200">{item.name}</span>
                <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-800 text-blue-400 border border-slate-700/60">
                  {item.category}
                </span>
              </div>
              <p className="text-[11px] text-slate-400 mt-1 line-clamp-1">{item.description}</p>
            </div>

            <Button
              size="sm"
              variant="outline"
              data-testid={`btn-add-transform-${item.name}`}
              onClick={() => onAddTransform({ name: item.name, params: { ...item.defaultParams } })}
              className="border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs h-7 px-2.5 ml-2 shrink-0"
            >
              <Plus className="h-3.5 w-3.5 mr-1" /> Add
            </Button>
          </div>
        ))}
      </div>
    </div>
  );
};
