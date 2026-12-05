import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { YamlConfigEditor, validateYamlFrontend } from './YamlConfigEditor';

describe('YamlConfigEditor', () => {
  it('validates YAML string and flags unknown keys or bad types', () => {
    const badYaml = `epochs: invalid_num\nepocsh: 10`;
    const errors = validateYamlFrontend(badYaml);

    expect(errors.length).toBe(2);
    expect(errors[0].message).toContain("Invalid type for 'epochs'");
    expect(errors[1].message).toContain("Unknown configuration key 'epocsh'");
  });

  it('renders validation status in UI when typing in editor', () => {
    const handleValidity = vi.fn();
    render(<YamlConfigEditor value="epochs: 10" onChange={() => {}} onValidityChange={handleValidity} />);

    expect(screen.getByTestId('yaml-validation-success')).toBeInTheDocument();

    render(<YamlConfigEditor value="epochs: not_a_number" onChange={() => {}} onValidityChange={handleValidity} />);
    expect(screen.getByTestId('yaml-validation-error')).toBeInTheDocument();
  });
});
