import type { ProjectClassCreate, ProjectRecipeId, TaskType } from '@vision-studio/shared-types';
import type { GeoBounds } from '@/api/geoApi';

interface ProjectRecipe {
  id: ProjectRecipeId;
  title: string;
  task: TaskType;
  description: string;
  starterLabels: string[];
  sample: string;
  sampleName: string;
  guidance: string;
  bounds?: GeoBounds;
}

export const projectRecipes: Record<ProjectRecipeId, ProjectRecipe> = {
  inspection: {
    id: 'inspection', title: 'Part Inspection', task: 'detection',
    description: 'Locate components in a top-down inspection image.',
    starterLabels: ['Housing', 'Spacer'], sample: '/inspection-bench.webp', sampleName: 'inspection-bench.webp',
    guidance: 'Draw a box around each housing and spacer.',
  },
  detection: {
    id: 'detection', title: 'Object Detection', task: 'detection',
    description: 'Identify objects using boxes and class labels.',
    starterLabels: ['Square', 'Disk'], sample: '/recipes/practice-shapes.png', sampleName: 'practice-shapes.png',
    guidance: 'Draw a tight box around the square and disk.',
  },
  segmentation: {
    id: 'segmentation', title: 'Mask Segmentation', task: 'segmentation',
    description: 'Trace object silhouettes with polygon masks.',
    starterLabels: ['Square', 'Disk'], sample: '/recipes/practice-shapes.png', sampleName: 'practice-shapes.png',
    guidance: 'Switch to the polygon tool and trace the boundary of each shape.',
  },
  aerial: {
    id: 'aerial', title: 'Aerial Mapping', task: 'detection',
    description: 'Locate features in a map-aligned practice image.',
    starterLabels: ['Building'], sample: '/recipes/practice-aerial.png', sampleName: 'practice-aerial.png',
    guidance: 'Draw boxes around building footprints, then open GeoAI map to check their placement.',
    bounds: { west: -7.641, south: 33.584, east: -7.631, north: 33.591 },
  },
};

export function recipeClasses(recipe: ProjectRecipe): ProjectClassCreate[] {
  const colors = ['#3B82F6', '#EF4444'];
  return recipe.starterLabels.map((name, index) => ({ name, color: colors[index % colors.length] }));
}
