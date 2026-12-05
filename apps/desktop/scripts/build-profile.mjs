const ML_MODULES = ['torch', 'torchvision', 'ultralytics', 'onnx', 'onnxruntime'];
const DEMO_ONLY_EXCLUDED_MODULES = [...ML_MODULES, 'matplotlib', 'pandas'];
const BASE_EXCLUDED_MODULES = ['pytest', 'IPython', 'tkinter'];

export function desktopBuildProfile(env = process.env, args = []) {
  const setting = env.VISIONSTUDIO_DESKTOP_ML;
  if (setting !== undefined && setting !== '' && setting !== '0' && setting !== '1') {
    throw new Error('VISIONSTUDIO_DESKTOP_ML must be 0 or 1.');
  }
  if (setting === '0' && args.includes('--ml')) {
    throw new Error('Do not combine --ml with VISIONSTUDIO_DESKTOP_ML=0.');
  }

  const mlEnabled = setting === '1' || args.includes('--ml');
  return {
    mlEnabled,
    requirementsFile: mlEnabled ? 'requirements-desktop-ml.txt' : 'requirements-desktop.txt',
    artifactName: `visionstudio-\${version}-\${os}-\${arch}${mlEnabled ? '-ml' : ''}.\${ext}`,
    excludedModules: [
      ...BASE_EXCLUDED_MODULES,
      ...(mlEnabled ? [] : DEMO_ONLY_EXCLUDED_MODULES),
    ],
    collectedPackages: mlEnabled ? ML_MODULES : [],
  };
}
