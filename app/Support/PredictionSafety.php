<?php
namespace App\Support;

final class PredictionSafety
{
    public const MISMATCH = 'Crop_mismatch';
    public const CROPS = ['Tomato','Potato','Corn','Pepper','Rice','Mango','Banana'];

    public static function cropOptions(): array
    {
        return ['Tomato'=>'Tomato','Potato'=>'Potato','Corn'=>'Corn','Pepper'=>'Bell Pepper','Rice'=>'Rice','Mango'=>'Mango','Banana'=>'Banana'];
    }

    public static function selectedRule(): array
    {
        return ['nullable','string','in:'.implode(',', self::CROPS)];
    }

    public static function confirm(array $result, ?string $selected): array
    {
        if ($result['predicted_class'] === self::MISMATCH || !$selected) return $result;
        $detected = explode('___', $result['predicted_class'], 2)[0];
        $raw = $result['raw'] ?? [];
        $raw['crop_confirmation'] = [
            'selected' => $selected,
            'detected' => $detected,
            'matched' => $selected === $detected && !($result['is_demo'] ?? false),
            'original_class' => $result['predicted_class'],
            'original_confidence' => $result['confidence'],
        ];
        $result['raw'] = $raw;
        if (!$raw['crop_confirmation']['matched']) {
            $result['predicted_class'] = self::MISMATCH;
            // Storage field is non-nullable. 0 is a sentinel, never a displayed score.
            $result['confidence'] = 0.0;
            $result['top_predictions'] = [];
        }
        return $result;
    }

    public static function mayShowGuidance(string $class, float $confidence, bool $demo, array $top, ?array $pipeline): bool
    {
        if ($class === self::MISMATCH || $demo || $confidence < (float) config('services.ai.low_confidence', .65)) return false;
        $crop = explode('___', $class, 2)[0];
        $sameCrop = array_values(array_filter($top, fn ($x) => str_starts_with((string) ($x['class'] ?? ''), $crop.'___')));
        $field = ($pipeline['method'] ?? null) === 'joint_class_probability_aggregation' ? 'within_crop_confidence' : 'confidence';
        if (count($sameCrop) > 1 && (float) ($sameCrop[0][$field] ?? 0) - (float) ($sameCrop[1][$field] ?? 0) < (float) config('services.ai.ambiguity_margin', .15)) return false;
        return true;
    }
}
