import React, { useState, useEffect } from 'react';
import { AlertCircle, CheckCircle2 } from 'lucide-react';

const ALLOWED_KEYS: Record<string, 'number' | 'string'> = {
  epochs: 'number',
  batch: 'number',
  imgsz: 'number',
  optimizer: 'string',
  lr0: 'number',
  model_variant: 'string',
  workers: 'number',
  patience: 'number',
  device: 'string',
  seed: 'number',
};

interface ValidationError {
  line: number;
  message: string;
}

export function validateYamlFrontend(yamlStr: string): ValidationError[] {
  const errors: ValidationError[] = [];
  const lines = yamlStr.split('\n');

  lines.forEach((line, idx) => {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) return;

    const colonIdx = trimmed.indexOf(':');
    if (colonIdx === -1) {
      errors.push({ line: idx + 1, message: `Syntax error: expected key: value pair` });
      return;
    }

    const key = trimmed.substring(0, colonIdx).trim();
    const val = trimmed.substring(colonIdx + 1).trim();

    if (!(key in ALLOWED_KEYS)) {
      errors.push({ line: idx + 1, message: `Unknown configuration key '${key}'.` });
      return;
    }

    const expectedType = ALLOWED_KEYS[key];
    if (expectedType === 'number') {
      const parsedNum = Number(val);
      if (isNaN(parsedNum)) {
        errors.push({ line: idx + 1, message: `Invalid type for '${key}': expected number, got '${val}'` });
      }
    }
  });

  return errors;
}

interface YamlConfigEditorProps {
  value: string;
  onChange: (val: string) => void;
  onValidityChange?: (isValid: boolean) => void;
}

export const YamlConfigEditor: React.FC<YamlConfigEditorProps> = ({
  value,
  onChange,
  onValidityChange,
}) => {
  const [errors, setErrors] = useState<ValidationError[]>([]);

  useEffect(() => {
    const errs = validateYamlFrontend(value);
    setErrors(errs);
    onValidityChange?.(errs.length === 0);
  }, [value, onValidityChange]);

  return (
    <div className="space-y-2 flex flex-col h-full">
      <div className="flex justify-between items-center text-xs">
        <label className="font-semibold text-slate-300">Hyperparameter Config (YAML)</label>
        {errors.length > 0 ? (
          <span className="flex items-center text-rose-400 gap-1 font-medium" data-testid="yaml-validation-error">
            <AlertCircle className="h-3.5 w-3.5" /> {errors.length} Validation Error{errors.length > 1 ? 's' : ''}
          </span>
        ) : (
          <span className="flex items-center text-emerald-400 gap-1 font-medium" data-testid="yaml-validation-success">
            <CheckCircle2 className="h-3.5 w-3.5" /> Config Valid
          </span>
        )}
      </div>

      <textarea
        data-testid="yaml-editor-textarea"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={10}
        className="w-full font-mono text-xs p-3 bg-slate-950 border border-slate-800 rounded-lg text-slate-100 focus:outline-none focus:border-brand-500 transition-colors resize-none shadow-inner"
        placeholder="epochs: 50&#10;batch: 16&#10;imgsz: 640&#10;optimizer: SGD"
      />

      {errors.length > 0 && (
        <div className="p-2.5 bg-rose-500/10 border border-rose-500/30 rounded-md space-y-1 max-h-24 overflow-y-auto">
          {errors.map((err, idx) => (
            <p key={idx} className="text-[11px] text-rose-300 flex items-start gap-1">
              <span className="font-mono text-rose-400 font-semibold shrink-0">Line {err.line}:</span> {err.message}
            </p>
          ))}
        </div>
      )}
    </div>
  );
};
