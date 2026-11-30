<?php

namespace App\Http\Controllers\Admin;

use App\Http\Controllers\Controller;
use App\Models\User;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Facades\Storage;
use Illuminate\View\View;

class UserController extends Controller
{
    public function index(Request $request): View
    {
        $request->validate(['q' => ['nullable', 'string', 'max:150']]);
        $search = trim((string) $request->input('q', ''));

        $query = User::query()->withCount('predictions')->orderByDesc('id');

        if ($search !== '') {
            $query->where(function ($query) use ($search): void {
                $query->where('name', 'like', '%' . $search . '%')
                    ->orWhere('email', 'like', '%' . $search . '%');
            });
        }

        return view('admin.users.index', [
            'users' => $query->paginate(20)->withQueryString(),
            'search' => $search,
        ]);
    }

    public function setStatus(Request $request, User $user): RedirectResponse
    {
        $this->ensureRegularUser($request, $user);

        $data = $request->validate([
            'is_active' => ['required', 'boolean'],
        ]);

        $user->is_active = (bool) $data['is_active'];
        $user->save();

        return redirect()->route('admin.users.index')
            ->with('success', $user->is_active ? 'User unblocked.' : 'User blocked.');
    }

    public function destroy(Request $request, User $user): RedirectResponse
    {
        $this->ensureRegularUser($request, $user);

        $data = $request->validate([
            'confirm_email' => ['required', 'string'],
        ]);

        if ($data['confirm_email'] !== $user->email) {
            return back()->withErrors([
                'confirm_email' => 'The email confirmation does not match.',
            ]);
        }

        // Both predictions and feedback are removed by their foreign-key
        // cascade rules. Polymorphic notifications require explicit deletion.
        $imagePaths = DB::transaction(function () use ($user): array {
            $paths = $user->predictions()
                ->pluck('image_path')
                ->filter()
                ->all();

            $user->notifications()->delete();
            DB::table('password_reset_tokens')
                ->where('email', $user->email)
                ->delete();

            $user->delete();

            return array_values($paths);
        });

        // Delete uploaded files after the transaction has committed.
        if ($imagePaths !== []) {
            try {
                if (!Storage::disk('public')->delete($imagePaths)) {
                    Log::warning('Could not remove every uploaded image for deleted user.');
                }
            } catch (\Throwable $exception) {
                report($exception);
            }
        }

        return redirect()->route('admin.users.index')
            ->with('success', 'User and associated scans, feedback and notifications deleted.');
    }

    private function ensureRegularUser(Request $request, User $user): void
    {
        abort_if(
            $user->is_admin || $request->user()->is($user),
            403,
            'Administrator accounts are protected from this action.'
        );
    }
}
