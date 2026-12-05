<?php

namespace App\Services;

use Illuminate\Http\UploadedFile;
use App\Support\PredictionSafety;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Log;
use RuntimeException;

class PlantDiseaseAiService
{
    public function predict(UploadedFile $image): array
    {
        $url = rtrim(
            config('services.ai.url'),
            '/'
        ) . '/predict';

        try {
            Log::info('AGROVISION_AI_REQUEST', [
                'url' => $url,
                'timeout' => config('services.ai.timeout', 30),
            ]);

            $response = Http::timeout(
                config('services.ai.timeout', 30)
            )
                ->attach(
                    'file',
                    fopen($image->getRealPath(), 'r'),
                    $image->getClientOriginalName()
                )
                ->post($url);

            if ($response->successful()) {
                $data = $response->json();

                Log::info('AGROVISION_AI_SUCCESS', [
                    'status' => $response->status(),
                    'predicted_class' => $data['predicted_class'] ?? null,
                ]);

                if (app()->environment('production') && ($data['is_demo'] ?? null) !== false) {
                    throw new RuntimeException('AI response did not explicitly identify itself as a real model.');
                }

                $data['is_demo'] = (bool) (
                    $data['is_demo'] ?? false
                );

                return $this->normalize($data);
            }

            // Diagnostic logging for Render routing errors
            Log::warning('AGROVISION_AI_API_DEBUG', [
                'url' => $url,
                'status' => $response->status(),
                'content_type' => $response->header('content-type'),
                'server' => $response->header('server'),
                'cf_ray' => $response->header('cf-ray'),
                'x_render_origin_server' => $response->header(
                    'x-render-origin-server'
                ),
                'response_preview' => substr(
                    $response->body(),
                    0,
                    200
                ),
            ]);

            // Determine whether the same Laravel server can reach FastAPI at all.
            // Only probe when Render returned the plain-text 404 seen in production.
            if ($response->status() === 404
                && str_contains((string) $response->header('content-type'), 'text/plain')) {
                $healthUrl = rtrim(config('services.ai.url'), '/') . '/health';

                try {
                    $health = Http::timeout(20)->get($healthUrl);

                    Log::warning('AGROVISION_AI_HEALTH_PROBE', [
                        'url' => $healthUrl,
                        'status' => $health->status(),
                        'content_type' => $health->header('content-type'),
                        'response_preview' => substr($health->body(), 0, 160),
                    ]);
                } catch (\Throwable $probeError) {
                    Log::warning('AGROVISION_AI_HEALTH_PROBE', [
                        'url' => $healthUrl,
                        'error' => $probeError->getMessage(),
                    ]);
                }
            }

            throw new RuntimeException(
                'AI service returned HTTP ' .
                $response->status() . '.'
            );

        } catch (\Throwable $e) {

            Log::error('AGROVISION_AI_CONNECTION_ERROR', [
                'url' => $url,
                'error' => $e->getMessage(),
            ]);

            if (app()->environment('production') || config('services.ai.experimental_v51', false) || !config('services.ai.allow_demo_fallback')) {
                throw new RuntimeException(
                    'AI service is unavailable: ' .
                    $e->getMessage(),
                    previous: $e
                );
            }

            return $this->demoPrediction($image);
        }
    }

    private function normalize(array $data): array
    {
        if (($data['model_version'] ?? '') === 'agrovision-mobilenetv3-tflite-v5.1') {
            return $this->normalizeV51($data);
        }
        if (($data['experimental'] ?? false) === true) {
            throw new RuntimeException('Unexpected experimental model.');
        }
        if (!isset(
            $data['predicted_class'],
            $data['confidence']
        )) {
            throw new RuntimeException(
                'AI service response is missing required fields.'
            );
        }

        if (!in_array($data['predicted_class'], config('plant_diseases.classes'), true)
            || !is_numeric($data['confidence']) || !is_finite((float) $data['confidence'])
            || (float) $data['confidence'] < 0 || (float) $data['confidence'] > 1) {
            throw new RuntimeException('Invalid model class or score.');
        }
        if (app()->environment('production') && (($data['is_demo'] ?? true) !== false
            || !in_array($data['model_version'] ?? '', ['agrovision-mobilenetv3-tflite-v1','agrovision-mobilenetv3-tflite-v2'], true))) {
            throw new RuntimeException('Unverified or demo model response rejected in production.');
        }

        return [
            'predicted_class' => (string) $data['predicted_class'],

            'confidence' => max(
                0,
                min(1, (float) $data['confidence'])
            ),

            'top_predictions' => array_slice(
                $data['top_predictions'] ?? [],
                0,
                3
            ),

            'model_version' => (string) (
                $data['model_version'] ?? 'unknown'
            ),

            'is_demo' => (bool) (
                $data['is_demo'] ?? false
            ),

            'raw' => $data,
        ];
    }

    private function normalizeV51(array $data): array
    {
        if (!config('services.ai.experimental_v51', false) || app()->environment('production')
            || ($data['experimental'] ?? null) !== true || ($data['is_demo'] ?? null) !== false
            || !is_bool($data['inconclusive'] ?? null)) {
            throw new RuntimeException('Experimental model not enabled or invalid.');
        }
        $version = 'agrovision-mobilenetv3-tflite-v5.1';
        if ($data['inconclusive']) {
            if (!array_key_exists('predicted_class', $data) || $data['predicted_class'] !== null
                || !array_key_exists('confidence', $data) || $data['confidence'] !== null
                || ($data['top_predictions'] ?? null) !== []
                || !in_array($data['reason'] ?? null, ['unsupported_or_unknown','uncertain_crop','model_disagreement','uncertain_disease'], true)) {
                throw new RuntimeException('Invalid inconclusive response.');
            }
            return ['predicted_class'=>PredictionSafety::MISMATCH,'confidence'=>0.0,
                'top_predictions'=>[],'model_version'=>$version,'is_demo'=>false,'raw'=>$data];
        }
        $score = static fn ($v) => (is_int($v) || is_float($v)) && is_finite((float) $v) && $v >= 0 && $v <= 1;
        $class = $data['predicted_class'] ?? null;
        $confidence = $data['confidence'] ?? null;
        $pipeline = $data['crop_pipeline'] ?? [];
        $top = $data['top_predictions'] ?? null;
        if (!is_string($class) || !in_array($class, config('plant_diseases.classes'), true)
            || !$score($confidence) || $confidence < .7 || !is_array($pipeline)
            || ($pipeline['method'] ?? null) !== 'independent_crop_disease_agreement'
            || ($pipeline['independent_plant_model'] ?? null) !== true
            || ($pipeline['plant_class'] ?? null) !== explode('___', $class, 2)[0]
            || !$score($pipeline['plant_confidence'] ?? null) || $pipeline['plant_confidence'] < .5
            || !$score($pipeline['plant_margin'] ?? null) || $pipeline['plant_margin'] < .05
            || !$score($pipeline['disease_confidence'] ?? null) || abs($pipeline['disease_confidence']-$confidence)>1e-6
            || !is_array($top) || !array_is_list($top) || count($top)<1 || count($top)>3
            || !is_array($top[0]) || ($top[0]['class'] ?? null)!==$class) {
            throw new RuntimeException('Invalid experimental diagnosis.');
        }
        $last=1.0; $seen=[];
        foreach ($top as $row) {
            if (!is_array($row) || !in_array($row['class'] ?? null, config('plant_diseases.classes'), true)
                || explode('___', $row['class'], 2)[0] !== $pipeline['plant_class']
                || !$score($row['confidence'] ?? null) || $row['confidence']>$last
                || isset($seen[$row['class']])) throw new RuntimeException('Invalid experimental ranking.');
            $last=$row['confidence']; $seen[$row['class']]=true;
        }
        if (abs($top[0]['confidence']-$confidence)>1e-6) throw new RuntimeException('Invalid experimental score.');
        return ['predicted_class'=>$class,'confidence'=>(float) $confidence,
            'top_predictions'=>$top,'model_version'=>$version,'is_demo'=>false,'raw'=>$data];
    }

    private function demoPrediction(UploadedFile $image): array
    {
        $classes = config('plant_diseases.classes');

        $hash = hash_file(
            'sha256',
            $image->getRealPath()
        );

        $index = hexdec(
            substr($hash, 0, 4)
        ) % count($classes);

        $ordered = [
            $classes[$index],
            $classes[($index + 5) % count($classes)],
            $classes[($index + 11) % count($classes)],
        ];

        $scores = [0.82, 0.11, 0.07];

        return [
            'predicted_class' => $ordered[0],

            'confidence' => $scores[0],

            'top_predictions' => [
                [
                    'class' => $ordered[0],
                    'confidence' => $scores[0],
                ],
                [
                    'class' => $ordered[1],
                    'confidence' => $scores[1],
                ],
                [
                    'class' => $ordered[2],
                    'confidence' => $scores[2],
                ],
            ],

            'model_version' => 'DEMO-FALLBACK-NOT-A-REAL-MODEL',

            'is_demo' => true,

            'raw' => [
                'warning' =>
                    'Development-only deterministic fallback. Do not report this as an AI result.',
            ],
        ];
    }

    public function confidenceLabel(float $score): string
    {
        if ($score >= config('services.ai.high_confidence', .85)) {
            return 'High confidence';
        }

        if ($score >= config('services.ai.low_confidence', .65)) {
            return 'Moderate confidence';
        }

        return 'Low confidence — upload another clear image';
    }
}
