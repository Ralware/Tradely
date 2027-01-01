import type {
  InputHTMLAttributes,
  ReactNode,
  TextareaHTMLAttributes,
} from 'react';
import { useId, useState } from 'react';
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
}
export function Field({ label, htmlFor, hint, error, children }: FieldProps) {
  return (
    <div>
      <label
        htmlFor={htmlFor}>
        {label}
      </label>
      {children}
      {error ? (
        <p id={htmlFor ? `${htmlFor}-message` : undefined} role="alert">{error}</p>
      ) : hint ? (
        <p id={htmlFor ? `${htmlFor}-message` : undefined}>{hint}</p>
      ) : null}
    </div>
  );
}
interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: ReactNode;
  error?: string | null;
}
export function Input({ label, hint, error, id, ...rest }: InputProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const [validation, setValidation] = useState<string | null>(null);
  const message = error || validation;
  const control = <input id={inputId}  {...rest}
    aria-invalid={Boolean(message)} aria-describedby={message || hint ? `${inputId}-message` : undefined}
    onInvalid={event => { event.preventDefault(); setValidation(inputError(event.currentTarget)); rest.onInvalid?.(event); }}
    onChange={event => { if (validation) setValidation(inputError(event.currentTarget)); rest.onChange?.(event); }} />;
  if (!label) {
    return <>{control}{message ? <p id={`${inputId}-message`} role="alert">{message}</p> : null}</>;
  }
  return (
    <Field label={label} htmlFor={inputId} hint={hint} error={message}>
      {control}
    </Field>
  );
}
export { Select } from './Select';
interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  hint?: ReactNode;
  error?: string | null;
}
export function Textarea({
  label,
  hint,
  error,
  id,
  ...rest
}: TextareaProps) {
  const generatedId = useId();
  const textareaId = id ?? generatedId;
  const control = (
    <textarea aria-invalid={Boolean(error)} aria-describedby={error || hint ? `${textareaId}-message` : undefined} id={textareaId}  {...rest} />
  );
  if (!label) {
    return control;
  }
  return (
    <Field
      label={label}
      htmlFor={textareaId}
      hint={hint}
      error={error}>
      {control}
    </Field>
  );
}
