<?php

namespace App\Support;

use App\Models\Disease;

class LocalizedDisease
{
    public static function name(?Disease $disease, ?string $classKey = null): string
    {
        $key = $classKey ?: $disease?->class_key;
        if (PredictionSafety::isInconclusive($key)) return __(PredictionSafety::resultLabel($key));

        if (app()->getLocale() === 'bn' && $key) {
            $translated = config('plant_diseases.bn_names.' . $key);
            if (is_string($translated) && $translated !== '') {
                return $translated;
            }
        }

        if ($disease) {
            return $disease->crop_name . ' · ' . $disease->disease_name;
        }

        return str_replace(['___', '_'], [' · ', ' '], (string) ($key ?: 'Unknown'));
    }

    public static function field(?Disease $disease, string $field): string
    {
        if (!$disease || !in_array($field, ['description', 'symptoms', 'cause', 'prevention', 'management'], true)) {
            return '';
        }

        if (app()->getLocale() === 'bn') {
            $databaseField = [
                'description' => 'bangla_description',
                'symptoms' => 'bangla_symptoms',
                'management' => 'bangla_management',
            ][$field] ?? null;

            if ($databaseField && filled($disease->{$databaseField})) {
                return $disease->{$databaseField};
            }

            $translated = config('disease_details_bn.' . $disease->class_key . '.' . $field);
            if (is_string($translated) && $translated !== '') {
                return $translated;
            }
        }

        return (string) ($disease->{$field} ?? '');
    }
}
