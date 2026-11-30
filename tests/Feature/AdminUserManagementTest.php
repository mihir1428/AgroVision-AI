<?php

namespace Tests\Feature;

use App\Models\Feedback;
use App\Models\Prediction;
use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Notifications\Notification;
use Illuminate\Support\Facades\Storage;
use Tests\TestCase;

class AdminUserManagementTest extends TestCase
{
    use RefreshDatabase;

    public function test_regular_user_cannot_access_user_management(): void
    {
        $user = User::factory()->create();
        $this->actingAs($user)->get('/admin/users')->assertForbidden();
    }

    public function test_admin_can_list_users(): void
    {
        $admin = User::factory()->create(['is_admin' => true]);
        $member = User::factory()->create();

        $this->actingAs($admin)
            ->get('/admin/users')
            ->assertOk()
            ->assertSee($member->email);
    }

    public function test_admin_can_block_and_unblock_regular_users(): void
    {
        $admin = User::factory()->create(['is_admin' => true]);
        $member = User::factory()->create();

        $this->actingAs($admin)
            ->patch('/admin/users/' . $member->id . '/status', ['is_active' => '0'])
            ->assertRedirect('/admin/users');

        $this->assertFalse($member->fresh()->is_active);

        $this->patch('/admin/users/' . $member->id . '/status', ['is_active' => '1'])
            ->assertRedirect('/admin/users');

        $this->assertTrue($member->fresh()->is_active);
    }

    public function test_blocked_user_cannot_log_in(): void
    {
        $member = User::factory()->create([
            'password' => 'Password123!',
            'is_active' => false,
        ]);

        $this->post('/login', [
            'email' => $member->email,
            'password' => 'Password123!',
        ])->assertSessionHasErrors('email');

        $this->assertGuest();
    }

    public function test_existing_session_is_logged_out_after_blocking(): void
    {
        $member = User::factory()->create(['is_active' => false]);

        $this->actingAs($member)
            ->get('/dashboard')
            ->assertRedirect('/login');

        $this->assertGuest();
    }

    public function test_admin_accounts_cannot_be_blocked_or_deleted(): void
    {
        $admin = User::factory()->create(['is_admin' => true]);
        $otherAdmin = User::factory()->create(['is_admin' => true]);

        $this->actingAs($admin)
            ->patch('/admin/users/' . $otherAdmin->id . '/status', ['is_active' => '0'])
            ->assertForbidden();

        $this->delete('/admin/users/' . $admin->id, [
            'confirm_email' => $admin->email,
        ])->assertForbidden();

        $this->assertDatabaseHas('users', ['id' => $admin->id]);
        $this->assertDatabaseHas('users', ['id' => $otherAdmin->id]);
    }

    public function test_delete_requires_exact_email_confirmation(): void
    {
        $admin = User::factory()->create(['is_admin' => true]);
        $member = User::factory()->create();

        $this->actingAs($admin)
            ->delete('/admin/users/' . $member->id, ['confirm_email' => 'wrong@example.com'])
            ->assertSessionHasErrors('confirm_email');

        $this->assertDatabaseHas('users', ['id' => $member->id]);
    }

    public function test_admin_delete_removes_related_records_and_uploaded_images(): void
    {
        Storage::fake('public');
        $admin = User::factory()->create(['is_admin' => true]);
        $member = User::factory()->create();
        $path = 'leaf-scans/test.jpg';
        Storage::disk('public')->put($path, 'test image');

        $prediction = Prediction::create([
            'user_id' => $member->id,
            'image_path' => $path,
            'predicted_class' => 'Pending',
            'confidence' => 0,
            'status' => 'failed',
        ]);

        Feedback::create([
            'user_id' => $member->id,
            'prediction_id' => $prediction->id,
            'is_correct' => false,
        ]);

        $member->notify(new UserManagementTestNotification());
        $this->assertCount(1, $member->notifications);

        $this->actingAs($admin)
            ->delete('/admin/users/' . $member->id, ['confirm_email' => $member->email])
            ->assertRedirect('/admin/users');

        $this->assertDatabaseMissing('users', ['id' => $member->id]);
        $this->assertDatabaseMissing('predictions', ['id' => $prediction->id]);
        $this->assertDatabaseMissing('feedback', ['prediction_id' => $prediction->id]);
        $this->assertDatabaseMissing('notifications', ['notifiable_id' => $member->id]);
        $this->assertFalse(Storage::disk('public')->exists($path));
        $this->assertDatabaseHas('users', ['id' => $admin->id]);
    }
}

class UserManagementTestNotification extends Notification
{
    public function via(object $notifiable): array
    {
        return ['database'];
    }

    public function toDatabase(object $notifiable): array
    {
        return ['message' => 'Test'];
    }
}
