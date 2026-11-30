<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

return new class extends Migration {
    public function up(): void
    {
        $rows = json_decode(file_get_contents(resource_path('data/v2-diseases.json')), true, 512, JSON_THROW_ON_ERROR);
        foreach ($rows as $row) {
            DB::table('diseases')->insertOrIgnore($row + ['created_at' => now(), 'updated_at' => now()]);
        }
    }

    public function down(): void
    {
        // Preserve disease IDs and historic predictions during rollback.
    }
};
