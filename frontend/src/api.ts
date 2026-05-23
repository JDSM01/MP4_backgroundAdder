import type { BuildOptions, ProbeResult } from './types';

const API_BASE = '/api';

export async function probeVideo(file: File): Promise<ProbeResult> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`${API_BASE}/probe`, { method: 'POST', body: formData });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Unknown error' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export async function buildVideo(
  video: File,
  background: File,
  opts: BuildOptions,
): Promise<Blob> {
  const formData = new FormData();
  formData.append('video_file', video);
  formData.append('background_file', background);
  formData.append('matting_model', opts.mattingModel);
  formData.append('downsample_ratio', String(opts.downsampleRatio));
  if (opts.outputName) formData.append('output_name', opts.outputName);

  const response = await fetch(`${API_BASE}/build`, { method: 'POST', body: formData });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Unknown error' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.blob();
}
