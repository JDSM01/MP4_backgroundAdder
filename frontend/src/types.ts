export interface ProbeResult {
  duration_seconds: number;
  width: number;
  height: number;
}

export type MattingModel = 'mobilenetv3' | 'resnet50';

export interface BuildOptions {
  mattingModel: MattingModel;
  downsampleRatio: number;   // 0.05 - 1.0
  outputName?: string;
}
