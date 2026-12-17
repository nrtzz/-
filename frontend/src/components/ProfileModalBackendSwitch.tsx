import { useTranslation } from 'react-i18next'
import type { ProfileBackend } from '../types'

interface ProfileModalBackendSwitchProps {
  backend: ProfileBackend
  onSelect: (backend: ProfileBackend) => void
}

/** Backend switcher for ProfileModal: OpenAI Responses (Codex) vs
 *  Anthropic-compatible (Claude Code CLI). */
export function ProfileModalBackendSwitch({
  backend,
  onSelect,
}: ProfileModalBackendSwitchProps) {
  const { t } = useTranslation()
  const isCodex = backend === 'codex'
  return (
    <div>
      <label className="block text-sm font-medium text-gray-700 mb-1">
        {t('profiles.backendType')}
      </label>
      <div className="grid grid-cols-2 gap-2">
        {(['codex', 'claude'] as ProfileBackend[]).map((value) => (
          <button
            key={value}
            type="button"
            data-testid={`profile-backend-${value}`}
            onClick={() => onSelect(value)}
            className={`px-3 py-2 rounded-lg border text-sm font-medium transition-colors ${
              backend === value
                ? 'border-indigo-600 bg-indigo-50 text-indigo-700'
                : 'border-gray-200 text-gray-700 hover:bg-gray-50'
            }`}
          >
            {t(
              value === 'codex'
                ? 'profiles.openaiResponses'
                : 'profiles.claudeCompatible',
            )}
          </button>
        ))}
      </div>
      <p className="mt-1 text-xs text-gray-500">
        {t(
          isCodex
            ? 'profiles.openaiResponsesHint'
            : 'profiles.claudeCompatibleHint',
        )}
      </p>
    </div>
  )
}
