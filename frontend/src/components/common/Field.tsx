import type {
  InputHTMLAttributes,
  ReactNode,
  TextareaHTMLAttributes,
} from 'react';
import { useId, useState } from 'react';
import { cn } from '../../utils/format';

const controlClasses = 'control';

export function inputError(input: HTMLInputElement): string | null {
  const { validity } = input;
  if (validity.valid) return null;
  if (validity.badInput) return 'Enter a number.';
  if (validity.valueMissing) return 'Enter a value.';
  if (validity.rangeUnderflow) return 'Enter a value of at least ' + input.min + '.';
  if (validity.rangeOverflow) return 'Enter a value no greater than ' + input.max + '.';
  if (validity.stepMismatch) return 'Enter a value in increments of ' + (input.step || '1') + '.';
  if (validity.tooLong) return 'Use ' + input.maxLength + ' characters or fewer.';
  if (validity.tooShort) return 'Use at least ' + input.minLength + ' characters.';
  return 'Check the value and try again.';
}

interface FieldProps {
  label: string;
  htmlFor?: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  className?: string;
}

export function Field({ label, htmlFor, hint, error, children, className }: FieldProps) {
  return (
    <div className={cn('min-w-0', className)}>
      <label
        htmlFor={htmlFor}
        className="mb-1 block text-2xs font-medium text-terminal-muted"
      >
        {label}
      </label>
      {children}
      {error ? (
        <p id={htmlFor ? `${htmlFor}-message` : undefined} role="alert" className="mt-0.5 text-2xs text-terminal-red">{error}</p>
      ) : hint ? (
        <p id={htmlFor ? `${htmlFor}-message` : undefined} className="mt-0.5 text-2xs text-terminal-muted">{hint}</p>
      ) : null}
    </div>
  );
}

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: ReactNode;
  error?: string | null;
  wrapperClassName?: string;
}

export function Input({ label, hint, error, wrapperClassName, id, className, ...rest }: InputProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const [validation, setValidation] = useState<string | null>(null);
  const message = error || validation;
  const control = <input id={inputId} className={cn(controlClasses, className)} {...rest}
    aria-invalid={Boolean(message)} aria-describedby={message || hint ? `${inputId}-message` : undefined}
    onInvalid={event => { event.preventDefault(); setValidation(inputError(event.currentTarget)); rest.onInvalid?.(event); }}
    onChange={event => { if (validation) setValidation(inputError(event.currentTarget)); rest.onChange?.(event); }} />;
  if (!label) {
    return <>{control}{message ? <p id={`${inputId}-message`} role="alert" className="mt-1 text-2xs text-terminal-red">{message}</p> : null}</>;
  }
  return (
    <Field label={label} htmlFor={inputId} hint={hint} error={message} className={wrapperClassName}>
      {control}
    </Field>
  );
}

export { Select } from './Select';

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  hint?: ReactNode;
  error?: string | null;
  wrapperClassName?: string;
}

export function Textarea({
  label,
  hint,
  error,
  wrapperClassName,
  id,
  className,
  ...rest
}: TextareaProps) {
  const generatedId = useId();
  const textareaId = id ?? generatedId;
  const control = (
    <textarea aria-invalid={Boolean(error)} aria-describedby={error || hint ? `${textareaId}-message` : undefined} id={textareaId} className={cn(controlClasses, 'min-h-[70px]', className)} {...rest} />
  );
  if (!label) {
    return control;
  }
  return (
    <Field
      label={label}
      htmlFor={textareaId}
      hint={hint}
      error={error}
      className={wrapperClassName}
    >
      {control}
    </Field>
  );
}
