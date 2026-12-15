import React, { useState } from 'react';
import { TaskType, ProjectClassCreate, ProjectCreate, ProjectRecipeId } from '@vision-studio/shared-types';
import { projectRecipes, recipeClasses } from '@/shared/lib/projectRecipes';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/shared/components/ui/dialog';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { Box, Layers, Image as ImageIcon, Crosshair, BoxSelect, Plus, Trash2, ArrowLeft, ArrowRight, Check } from 'lucide-react';

interface CreateProjectWizardProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (data: ProjectCreate) => Promise<void>;
  guided?: boolean;
}

const TASK_TYPES: { type: TaskType; label: string; description: string; icon: React.ReactNode }[] = [
  {
    type: 'detection',
    label: 'Object Detection',
    description: 'Bounding boxes tagging object location and class.',
    icon: <Box className="h-6 w-6 text-brand-400" />,
  },
  {
    type: 'segmentation',
    label: 'Instance Segmentation',
    description: 'Pixel-level polygon masks around objects.',
    icon: <Layers className="h-6 w-6 text-emerald-400" />,
  },
  {
    type: 'classification',
    label: 'Image Classification',
    description: 'Single or multi-label tag for the full image.',
    icon: <ImageIcon className="h-6 w-6 text-purple-400" />,
  },
  {
    type: 'pose',
    label: 'Keypoint / Pose Estimation',
    description: 'Joint coordinates and skeletal keypoints.',
    icon: <Crosshair className="h-6 w-6 text-amber-400" />,
  },
  {
    type: 'obb',
    label: 'Oriented Bounding Box',
    description: 'Rotated bounding boxes for aerial or text detection.',
    icon: <BoxSelect className="h-6 w-6 text-brand-400" />,
  },
];

const DEFAULT_COLORS = ['#EF4444', '#10B981', '#3B82F6', '#F59E0B', '#8B5CF6', '#EC4899', '#06B6D4'];

export const CreateProjectWizard: React.FC<CreateProjectWizardProps> = ({
  isOpen,
  onClose,
  onSubmit,
  guided = false,
}) => {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [selectedTaskType, setSelectedTaskType] = useState<TaskType | null>(null);
  const [recipeId, setRecipeId] = useState<ProjectRecipeId>();
  const [classes, setClasses] = useState<ProjectClassCreate[]>([
    { name: 'object', color: '#3B82F6' },
  ]);
  const [newClassName, setNewClassName] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const resetForm = () => {
    setStep(1);
    setName('');
    setDescription('');
    setSelectedTaskType(null);
    setRecipeId(undefined);
    setClasses([{ name: 'object', color: '#3B82F6' }]);
    setNewClassName('');
    setErrorMsg(null);
  };

  const handleClose = () => {
    resetForm();
    onClose();
  };

  const handleNextFromStep1 = () => {
    if (!name.trim()) {
      setErrorMsg('Project name is required.');
      return;
    }
    setErrorMsg(null);
    setStep(2);
  };

  const handleNextFromStep2 = () => {
    if (!selectedTaskType) {
      setErrorMsg('Please select a computer vision task type.');
      return;
    }
    setErrorMsg(null);
    setStep(3);
  };

  const handleAddClass = () => {
    if (!newClassName.trim()) return;
    if (classes.some((c) => c.name.toLowerCase() === newClassName.trim().toLowerCase())) {
      setErrorMsg(`Class '${newClassName.trim()}' already exists.`);
      return;
    }
    const nextColor = DEFAULT_COLORS[classes.length % DEFAULT_COLORS.length];
    setClasses([...classes, { name: newClassName.trim(), color: nextColor }]);
    setNewClassName('');
    setErrorMsg(null);
  };

  const handleRemoveClass = (index: number) => {
    if (classes.length <= 1) {
      setErrorMsg('A project must have at least 1 class.');
      return;
    }
    setClasses(classes.filter((_, i) => i !== index));
    setErrorMsg(null);
  };

  const handleSubmitFinal = async () => {
    if (!selectedTaskType) {
      setErrorMsg('Task type required.');
      return;
    }
    if (classes.length === 0) {
      setErrorMsg('At least 1 class is required.');
      return;
    }

    setIsSubmitting(true);
    setErrorMsg(null);

    try {
      await onSubmit({
        name: name.trim(),
        task_type: selectedTaskType,
        ...(recipeId ? { recipe_id: recipeId } : {}),
        description: description.trim() || undefined,
        classes,
      });
      handleClose();
    } catch (err: any) {
      setErrorMsg(err.message || 'Failed to create project.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && handleClose()}>
      <DialogContent className="max-w-xl bg-slate-900 border-slate-800 text-slate-100">
        <DialogHeader>
          <DialogTitle className="text-xl font-semibold text-slate-50">Create New CV Project</DialogTitle>
          <DialogDescription className="text-sm text-slate-400">
            Step {step} of 3 · {step === 1 ? 'Project details' : step === 2 ? guided ? 'Choose a recipe' : 'Select task type' : 'Define class schema'}
          </DialogDescription>
        </DialogHeader>

        {errorMsg && (
          <div data-testid="wizard-error" role="alert" className="bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs px-3 py-2 rounded-md">
            {errorMsg}
          </div>
        )}

        {step === 1 && (
          <div className="space-y-4 py-2">
            <div className="space-y-2">
              <label htmlFor="project-name" className="text-xs font-semibold text-slate-300">Project Name *</label>
              <Input
                id="project-name"
                data-testid="input-project-name"
                placeholder="e.g. Autonomous Traffic Detection"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="bg-slate-800/60 border-slate-700 text-slate-100"
              />
            </div>

            <div className="space-y-2">
              <label htmlFor="project-description" className="text-xs font-semibold text-slate-300">Description (Optional)</label>
              <Input
                id="project-description"
                data-testid="input-project-description"
                placeholder="e.g. Satellite tiles of a coastal watershed"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="bg-slate-800/60 border-slate-700 text-slate-100"
              />
            </div>
          </div>
        )}

        {step === 2 && guided && (
          <div className="grid gap-2 max-h-[420px] overflow-y-auto pr-1" role="group" aria-label="Project recipes">
            {Object.values(projectRecipes).filter((recipe) => recipe.id !== 'inspection').map((recipe) => (
              <button type="button" key={recipe.id} aria-pressed={recipeId === recipe.id}
                autoFocus={recipe.id === (recipeId ?? 'detection')}
                className="recipe-choice"
                onClick={() => {
                  if (recipeId !== recipe.id) setClasses(recipeClasses(recipe));
                  setRecipeId(recipe.id);
                  setSelectedTaskType(recipe.task);
                  setErrorMsg(null);
                }}>
                <img src={recipe.sample} alt="" width={88} height={58} />
                <span><strong>{recipe.title}</strong><small>{recipe.description}</small></span>
                {recipeId === recipe.id && <Check size={16} aria-hidden="true" />}
              </button>
            ))}
          </div>
        )}

        {step === 2 && !guided && (
          <div className="grid grid-cols-1 gap-3 py-2 max-h-[360px] overflow-y-auto pr-1">
            {TASK_TYPES.map((t) => {
              const isSelected = selectedTaskType === t.type;
              return (
                <button
                  type="button"
                  key={t.type}
                  data-testid={`task-type-card-${t.type}`}
                  aria-pressed={isSelected}
                  autoFocus={t.type === (selectedTaskType ?? 'detection')}
                  onClick={() => {
                    setSelectedTaskType(t.type);
                    setErrorMsg(null);
                  }}
                  className={`flex items-start gap-4 rounded-xl border p-4 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-400 ${
                    isSelected
                      ? 'bg-brand-600/15 border-brand-500'
                      : 'bg-slate-800/40 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <span className="rounded-lg bg-slate-800 p-2" aria-hidden="true">{t.icon}</span>
                  <span className="flex-1">
                    <span className="flex justify-between items-center">
                      <span className="font-semibold text-sm text-slate-100">{t.label}</span>
                      {isSelected && <Check className="h-4 w-4 text-brand-400" />}
                    </span>
                    <span className="mt-1 block text-xs text-slate-400">{t.description}</span>
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {step === 3 && (
          <div className="space-y-4 py-2">
            <div className="flex gap-2">
              <Input
                aria-label="New class name"
                autoFocus
                placeholder="Add class name (e.g. car, pedestrian)"
                value={newClassName}
                onChange={(e) => setNewClassName(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleAddClass()}
                className="bg-slate-800/60 border-slate-700 text-slate-100 flex-1"
              />
              <Button onClick={handleAddClass} size="sm" className="bg-brand-600 hover:bg-brand-500">
                <Plus className="h-4 w-4 mr-1" /> Add Class
              </Button>
            </div>

            <div className="space-y-2 max-h-[220px] overflow-y-auto pr-1">
              {classes.map((cls, idx) => (
                <div key={idx} className="flex items-center justify-between p-2.5 rounded-md bg-slate-800/50 border border-slate-800">
                  <div className="flex items-center gap-3">
                    <input
                      type="color"
                      aria-label={`Color for ${cls.name}`}
                      value={cls.color}
                      onChange={(e) => {
                        const updated = [...classes];
                        updated[idx].color = e.target.value;
                        setClasses(updated);
                      }}
                      className="w-6 h-6 rounded cursor-pointer border-0 bg-transparent"
                    />
                    <span className="text-sm font-medium text-slate-200">{cls.name}</span>
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Remove class ${cls.name}`}
                    onClick={() => handleRemoveClass(idx)}
                    className="text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 h-7 w-7 p-0"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>
          </div>
        )}

        <DialogFooter className="flex justify-between items-center pt-4 border-t border-slate-800">
          <div>
            {step > 1 && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setErrorMsg(null);
                  setStep((step - 1) as 1 | 2);
                }}
                className="border-slate-700 text-slate-300 hover:bg-slate-800"
              >
                <ArrowLeft className="h-4 w-4 mr-1" /> Back
              </Button>
            )}
          </div>

          <div className="flex gap-2">
            <Button variant="ghost" size="sm" onClick={handleClose} className="text-slate-400 hover:bg-slate-800">
              Cancel
            </Button>

            {step < 3 ? (
              <Button
                data-testid="btn-next-step"
                size="sm"
                onClick={step === 1 ? handleNextFromStep1 : handleNextFromStep2}
                className="bg-brand-600 hover:bg-brand-500 text-primary-foreground"
              >
                Next <ArrowRight className="h-4 w-4 ml-1" />
              </Button>
            ) : (
              <Button
                data-testid="btn-submit-create-project"
                size="sm"
                onClick={handleSubmitFinal}
                disabled={isSubmitting}
                className="bg-emerald-600 hover:bg-emerald-500 text-primary-foreground"
              >
                {isSubmitting ? 'Creating...' : 'Create Project'}
              </Button>
            )}
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
