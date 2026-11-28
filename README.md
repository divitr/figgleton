# figgleton

custom figure generation and plotting library #figgleeverything

## install

```sh
git clone https://github.com/divitr/figgleton
figgleton/scripts/install.sh
```

needs python 3.12 and [uv](https://docs.astral.sh/uv/).

## start

```sh
cd myproject
fig init .        # makes figs/
fig dev           # opens figgleton studio in your browser
```

1. save data from your script:

   ```python
   import figgleton as fig
   fig.save(...)
   ```

2. describe the figure in `figs/project.figs`:

   ```
   fig escape [wide]:
     xy escape: eps -> tau, loglog
   ```

3. save to rebuild the figure. outputs go to `figs/out/{paper,slides,web}/`.

see docs for more details.

*[disclaimer]* this was vibecoded in a few hours, might be a bit jank. i'll try to fix issues as i encounter them.
