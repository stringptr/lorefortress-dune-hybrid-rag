import { useRef } from "react";

export default function PromptBox({
  id,
  value,
  setValue,
  onSubmit,
  loading,
  submitLabel,
  loadingLabel,
  placeholder,
  examples = [],
  options,
}) {
  const input = useRef(null);

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form.requestSubmit();
    }
  }

  function pick(text) {
    setValue(text);
    input.current?.focus();
  }

  return (
    <section className="prompt-stage">
      <form className="prompt-box" onSubmit={onSubmit}>
        <label className="prompt-label" htmlFor={id}>
          Pertanyaan
        </label>
        <textarea
          id={id}
          ref={input}
          className="prompt-input"
          rows={3}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          autoComplete="off"
        />

        <div className="prompt-foot">
          <div className="prompt-options">{options}</div>
          <button
            type="submit"
            className="prompt-send"
            disabled={loading || !value.trim()}
          >
            {loading ? loadingLabel : submitLabel}
            <span aria-hidden="true">→</span>
          </button>
        </div>
      </form>

      {examples.length > 0 && (
        <div className="prompt-examples">
          <span className="examples-label">Contoh</span>
          {examples.map((text) => (
            <button
              key={text}
              type="button"
              className="example-chip"
              title={text}
              onClick={() => pick(text)}
            >
              {text}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
